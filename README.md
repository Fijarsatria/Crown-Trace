# CrownTrace

**Inventaris pohon kelapa sawit dari citra drone**

CrownTrace menghitung pohon dari satu atau beberapa citra dan menampilkan hasilnya di peta. Pengguna bisa menambah foto pada proyek yang sama, mengoreksi titik pohon, menggambar jalur kebun, dan menghasilkan laporan inventaris.

![Contoh citra kebun untuk inventaris sawit](Sistem/web/workspace-preview.svg)

## Mulai

Klik dua kali **Buka.cmd** di Windows. Dari beranda, pilih **Mulai analisis**. Jendela CMD menampilkan log dan dapat ditutup untuk menghentikan aplikasi.

<details>
<summary>Pemasangan awal</summary>

Pasang Python dan dependensi di folder proyek.

```powershell
python -m venv .venv
& .\.venv\Scripts\python.exe -m pip install -r Sistem/requirements.txt
```

GeoTIFF memerlukan QGIS/GDAL. Untuk inferensi, siapkan checkpoint sesuai [referensi data dan model](Sistem/docs/DATA_AND_MODELS.md).

</details>

## Alur pengguna

1. **Unggah.** Pilih JPG, PNG, AVIF, atau GeoTIFF. Foto biasa langsung terlihat pada pratinjau. GeoTIFF tampil setelah dibaca oleh pemroses.
2. **Analisis.** CrownTrace menandai pohon dan menyajikan jumlah per area. Tambahkan foto tanpa membuat proyek baru. Peta disusun lagi dari hasil yang sudah tersimpan dan foto tambahan.
3. **Tinjau.** Tambah, geser atau hapus titik pohon. Untuk jalan, gambar garis di peta. Pada GeoTIFF berkoordinat, impor juga batas blok atau jalur GeoJSON WGS84 bila tersedia. Batas blok dipakai menghitung rekap per blok.
4. **Unduh.** Pilih layer ZIP, Excel, PDF, atau Word. Laporan memuat rekap dan peta bertanda. Paket layer berisi GeoJSON untuk hasil GeoTIFF yang memiliki transformasi koordinat, serta layer piksel untuk foto dan mosaik relatif.

## Rancangan dan keputusan

| Bagian | Keputusan |
|---|---|
| Antarmuka | Beranda terpisah dari ruang analisis. Pratinjau, layer, dan koreksi dipusatkan di area peta. |
| Proyek tersimpan | Foto tambahan masuk ke antrean yang sama. Hasil inferensi per foto lama dipakai lagi. Foto dengan berkas identik tidak dihitung dua kali. |
| Pemetaan | Foto dengan kecocokan overlap yang terverifikasi dapat disusun menjadi mosaik relatif. Jika kecocokannya belum cukup, area dilaporkan terpisah. |
| Koreksi | Titik dan jalur ditautkan ke foto sumber agar bisa dipetakan kembali saat susunan berubah. Koreksi yang tidak dapat dicocokkan ditandai untuk ditinjau. |
| Ekspor | Hitungan dan titik diambil dari hasil yang sudah dikoreksi. Penambahan marker manual tidak membentuk poligon tajuk baru. |

## Fokus penelitian

**Pertanyaan riset.** Apakah penyatuan prediksi yang mewakili pohon yang sama memperbaiki hitungan per blok pada ortofoto drone?

**Evaluasi yang direncanakan.** Bandingkan detektor yang sama dengan dan tanpa penyatuan prediksi, lalu bandingkan dengan satu baseline YOLO. Gunakan area uji terpisah dan pohon yang ditandai manual sebagai acuan. Laporkan galat hitungan per blok, pohon terlewat, dan deteksi ganda. Studi ini memakai citra satu tanggal.

Riset oleh **Fijar Satria Pinandita Mangkauna**, Teknologi Informasi, Telkom University.
