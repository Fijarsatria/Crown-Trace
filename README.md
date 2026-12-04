# CrownTrace

**Inventaris pohon kelapa sawit dari citra drone**

CrownTrace menghitung pohon dari satu atau beberapa citra dan menampilkan hasilnya di peta. Pada ortomosaik GeoTIFF, pengguna dapat menggambar area yang ingin dianalisis, mengimpor batas blok, mengoreksi hasil, dan mengekspor inventaris.

![Contoh citra kebun untuk inventaris sawit](Sistem/web/workspace-preview.svg)

## Mulai

Klik dua kali **Buka.cmd** di Windows. Dari beranda, pilih **Buka Dashboard**. Jendela CMD menampilkan log dan dapat ditutup untuk menghentikan aplikasi.

<details>
<summary>Pemasangan awal</summary>

Pasang Python dan dependensi di folder proyek.

```powershell
python -m venv .venv
& .\.venv\Scripts\python.exe -m pip install -r Sistem/requirements.txt
```

GeoTIFF memerlukan QGIS/GDAL. Untuk inferensi, siapkan checkpoint sesuai [referensi data dan model](Sistem/docs/DATA_AND_MODELS.md).

</details>

## Hosting

Jalankan `docker build -t crowntrace .` dari folder proyek yang memuat bobot model aktif. Untuk hosting, jalankan image di satu instance dengan HTTPS, teruskan port `8080`, atur secret `CROWNTRACE_ACCESS_PASSWORD`, dan gunakan disk persisten yang dapat ditulis pengguna UID `10001` pada `/var/lib/crowntrace`. Nama pengguna untuk masuk adalah `crowntrace`. Satu instance merupakan ruang kerja bersama bagi pengguna yang memiliki sandi.

Konteks build mencakup kode, aset web, dan bobot yang diperlukan untuk inferensi. Model dan data lokal yang dikecualikan Git tidak tersedia ketika membangun langsung dari clone GitHub. Gunakan image registry privat untuk mengirim image ke server.

## Alur pengguna

1. **Unggah.** Pilih JPG, PNG, AVIF, atau GeoTIFF. Untuk satu GeoTIFF, tekan **Pratinjau & pilih area**, lalu gambar batas deteksi langsung di citra. Jika batas resmi tersedia, impor GeoJSON WGS84 sebelum analisis.
2. **Analisis.** CrownTrace membaca potongan citra pada area yang dipilih, menyatukan kandidat dari jendela yang bertumpang tindih, dan menyajikan jumlah per area. Dashboard menampilkan durasi pemrosesan server.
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

**Pertanyaan riset.** Apakah inventaris berbantuan CrownTrace memperpendek waktu untuk menghasilkan rekap pohon dan peta titik yang memenuhi kriteria ketelitian, dibanding digitasi manual di QGIS?

**Evaluasi yang direncanakan.** Ukur waktu hingga hasil diperiksa dan diekspor pada kedua alur. Cocokkan titik hasil dengan anotasi acuan independen, lalu hitung galat per blok, pohon terlewat, dan deteksi ganda. Uji pengaruh deduplikasi secara terpisah dengan kandidat mentah yang sama.

[Panduan demo dan pembahasan riset](Sistem/docs/DEMO_DAN_RISET.md) berisi contoh data, konfigurasi model, dan poin yang dapat dibahas bersama tim.
