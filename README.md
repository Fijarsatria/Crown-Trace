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

Di Windows, buka [Buka.cmd](Buka.cmd), pilih **1. Inspeksi tajuk**, lalu klik **Lihat simulasi**. Gunakan **2. Analisis citra** untuk mengolah survei.

<details>
<summary>Jalankan dari PowerShell</summary>

Jalankan perintah ini dari folder utama proyek.

```powershell
python -m venv .venv
& .\.venv\Scripts\python.exe -m pip install -r Sistem/requirements.txt
Set-Location Sistem
& ..\.venv\Scripts\python.exe -m crowntrace.server --port 8767 --open-browser --browser-page /rencana-inspeksi
```

</details>

> [!NOTE]
> GitHub memuat kode dan simulasi sintetis. Analisis GeoTIFF nyata memerlukan QGIS/GDAL dan checkpoint yang kompatibel. Lihat [panduan penggunaan](Sistem/docs/QUICKSTART.md) dan [data serta model](Sistem/docs/DATA_AND_MODELS.md).

## Benchmark

**CrownPrompt Fast** dipilih untuk persiapan survei multitemporal berdasarkan AP75 validasi tertinggi dari lima konfigurasi. Tabel di bawah memakai 20 citra uji Trees v3 dengan 668 poligon.

| Profil | AP75 mask | mAP50–95 mask |
|---|---:|---:|
| **CrownPrompt Fast** | **13,02%** | **34,11%** |
| CrownTrace General Recall | 12,88% | 29,85% |

AP75 menguji kecocokan bentuk segmen dengan batas yang lebih ketat. Hasil ini berasal dari benchmark eksploratif. Validasi perubahan antar-penerbangan dan manfaat rute bagi petugas memerlukan survei independen. [Hasil multitemporal](Hasil/Multitemporal/README.md)

## Struktur proyek

| Bagian | Isi |
|---|---|
| [Riset.ipynb](Riset.ipynb) | Notebook persiapan data, eksperimen, dan evaluasi |
| [Hasil](Hasil/) | Ringkasan penelitian dan hasil uji multitemporal |
| [Sistem](Sistem/) | Kode WebGIS, inferensi, dokumentasi, dan pengujian |
