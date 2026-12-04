# Demo CrownTrace dan pembahasan riset

## Jalankan demo

Buka [Dashboard lokal](http://127.0.0.1:8767/dashboard). Di Windows, jalankan **Buka.cmd** dari folder CrownTrace jika server belum menyala. Untuk cara instalasi, ikuti [README proyek](../../README.md#mulai).

| Berkas dalam `Sistem/data/UJI_MEETING` | Kegunaan |
| --- | --- |
| `01_Ortomosaik_Demo_MOPAD.tif` | Ortomosaik contoh 2.800 × 2.300 piksel. Gunakan untuk menggambar area pilihan sebelum analisis. Koordinat dan luas berfungsi sebagai demonstrasi. |
| `02_Batas_Blok_Demo.geojson` | Dua batas blok WGS84 untuk ortomosaik contoh. Pilih Barat saja, Timur saja, atau keduanya. |
| `03_Citra_Palangka_08.png` | Citra RGB alternatif untuk menguji hitungan satu foto. Aplikasi menampilkan posisi dalam piksel. |

Folder di atas tersedia pada salinan kerja yang sudah disiapkan. Data dan bobot model tidak disertakan dalam repositori sumber. Rujuk [data dan model](DATA_AND_MODELS.md), [MOPAD](https://github.com/rs-dl/MOPAD), dan [OilPalm_Dataset.id](https://doi.org/10.17632/xj4rs77c4j.1) untuk menelusuri sumber.

1. Pilih ortomosaik, lalu tekan **Pratinjau & pilih area**. Letakkan titik mengelilingi bagian kebun yang ingin dihitung. Gunakan **Tutup area** untuk membuat area pertama. Ulangi untuk area yang terpisah, lalu tekan **Analisis area pilihan**.
2. Jelaskan bahwa bagian di luar batas dibuat redup pada pratinjau. Model melewatkan jendela yang seluruhnya di luar pilihan. Bagian jendela yang menyeberangi batas dimask; pusat kandidat di luar batas tidak masuk hasil.
3. Tunjukkan batas, titik pohon, kontur, jumlah per area, dan durasi analisis. Koreksi satu titik sebagai contoh, lalu buka **Ekspor laporan**. Gunakan GeoJSON demo pada proyek lain jika ingin memperagakan penghitungan berdasarkan batas yang sudah ada.

## Penjelasan satu menit untuk pembimbing

> CrownTrace membantu pengelola mengetahui jumlah pohon sawit dan lokasinya per blok dari satu ortomosaik drone. Dalam demo ini saya bisa membatasi area supaya pohon di sebelah kebun tidak ikut dihitung. Model memberi titik kandidat dan kontur. Petugas meninjau, mengoreksi titik yang keliru, lalu mengekspor rekap. Kami ingin menguji apakah alur ini menghemat waktu sambil menghasilkan hitungan dan lokasi yang memenuhi toleransi inventaris dibanding digitasi manual di QGIS.

## Model yang digunakan dalam demo GeoTIFF

| Parameter | Nilai dan fungsinya |
| --- | --- |
| Profil | **General Recall**. Detektor **MultiScaleCrownNet** yang telah dilatih untuk menemukan tajuk, dengan bobot `best.pth@bd83e95745bb` pada instalasi demo. |
| Deteksi → kontur | Detektor mengusulkan posisi pusat dan kotak. **CrownPrompt 128** memperkirakan kontur tajuk dari kandidat yang dipertahankan. |
| Jendela inferensi | **1.024 × 1.024 piksel** dan **overlap nominal 20%**. Overlap memberi konteks untuk pohon di sambungan jendela. |
| Ambang deteksi | **0,30**. Kandidat berulang dari jendela bertumpang tindih diperiksa dengan kedekatan pusat dan tumpang tindih kotak. |
| Waktu analisis | Dari worker mulai memproses hingga peta tersusun. Unggah, antrean, pemeriksaan petugas, dan ekspor perlu dicatat terpisah dalam eksperimen. |

Untuk input baru, **General Recall** menghasilkan kandidat pohon tanpa label kondisi. Warna tajuk dari RGB saja belum cukup untuk menyimpulkan diagnosis kesehatan.

## Cara menjelaskan eksperimen

- **Pembanding utama.** Operator menandai satu titik per pohon di QGIS, lalu QGIS merekap titik per blok. Di CrownTrace, operator berangkat dari kandidat AI dan mengoreksinya. Kedua alur mulai dari citra dan poligon yang sama dan berhenti saat peta titik serta rekap yang sudah diperiksa diekspor.
- **Acuan.** Dua penilai membuat peta acuan sebelum melihat hasil kedua alur. Pisahkan kebun atau ortomosaik untuk pelatihan, penyesuaian parameter, dan pengujian.
- **Ukuran kinerja.** Catat waktu hingga ekspor, selisih jumlah per blok, ketepatan lokasi, pohon terlewat, dan titik ganda. Satu pohon acuan hanya boleh dicocokkan dengan satu prediksi.
- **Uji deduplikasi.** Gunakan kandidat awal yang sama dengan dan tanpa penyatuan. Periksa juga apakah dua pohon yang berdekatan keliru disatukan.
- **Pembanding AI.** Deepness dapat menjalankan detektor ONNX dan menyediakan YOLOv9 untuk tajuk. ArcGIS Palm Tree Detection memakai Faster R-CNN. Klaim keunggulan memerlukan evaluasi pada ortomosaik dan anotasi yang sama.
- **Status bukti.** Paper sudah punya pilot penghitungan pada satu grup MOPAD. Hasil pilot dan pengujian fungsi demo belum mengukur penghematan waktu kerja petugas atau akurasi untuk seluruh perkebunan. Angka penelitian utama menunggu eksperimen berpasangan.

Rujukan teknis tersedia di [catatan benchmark](../../Hasil/BENCHMARK.md), [Deepness Model Zoo](https://qgis-plugin-deepness.readthedocs.io/en/latest/main/main_model_zoo.html), dan [ArcGIS Palm Tree Detection](https://doc.arcgis.com/en/pretrained-models/latest/imagery/introduction-to-palm-tree-detection.htm).
