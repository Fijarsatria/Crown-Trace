# CrownTrace — Benchmark terukur

**Protokol:** perbandingan pada data/jenis label yang sama; angka antara tabel berbeda tidak dapat dibanding langsung. Versi appearance adalah pengujian ulang eksploratif, bukan test independen baru.

## 1. Deteksi satelit — CROPTD Region B

| Model | Tile | Precision@.50 | Recall@.50 | F1@.50 | MAE hitungan/tile |
|---|---:|---:|---:|---:|---:|
| Detektor MOPAD aktif (cross-domain) | 300 | 0.00% | 0.00% | 0.00% | 50.54 |
| Warm-start generalis | 300 | 65.91% | 12.15% | 20.52% | 44.02 |
| CROPTD transfer v2 (test pertama) | 300 | 93.85% | 65.55% | 77.19% | 16.92 |
| CROPTD appearance v3 (test ulang) | 300 | 94.24% | 72.62% | 82.03% | 13.25 |

Reference 16.192 bbox occurrences, bukan pohon fisik unik. A train dan val berbeda parent block; B tidak masuk training.

| Parent block B | F1 v2 | F1 v3 |
|---|---:|---:|
| 2000_3500 | 22.84% | 48.48% |
| 2500_4520 | 90.46% | 91.54% |
| 3500_1500 | 87.80% | 91.75% |
| 4000_500 | 92.48% | 93.22% |
| 500_4520 | 72.32% | 76.16% |

Macro F1 per parent block: 73.18% → 80.23%. Blok terlemah masih perlu data representatif.

## 2. Deteksi drone — Mendeley V2 test

| Model | Tile | Precision@.50 | Recall@.50 | F1@.50 | MAE hitungan/tile |
|---|---:|---:|---:|---:|---:|
| YOLOv8s West Africa (public ONNX) | 118 | 50.90% | 35.16% | 41.59% | 1.98 |
| CrownTrace close_recall | 118 | 83.21% | 88.28% | 85.67% | 0.79 |

640 bbox acuan. Model eksternal berasal dari perkebunan Afrika Barat; model lokal sudah dilatih pada train Mendeley. Ini membandingkan generalisasi transfer vs spesialis domain, bukan arsitektur dengan anggaran training identik.

## 3. Instance mask — Trees v3 grouped test

| Model | AP50 mask | AP75 mask | mAP50–95 mask | Recall@.75 | Recall tajuk kecil@.75 |
|---|---:|---:|---:|---:|---:|
| CrownTrace aktif | 93.82% | 14.59% | 37.10% | 33.68% | 13.17% |
| OAM transfer (ditolak) | 93.77% | 13.44% | 36.38% | 31.74% | 12.57% |
| YOLO11n-seg (12 epoch CPU) | 79.60% | 1.86% | 23.71% | 11.83% | 0.00% |

20 citra / 668 polygon. OAM transfer ditolak karena AP tinggi, mAP, dan strict recall turun. Test sudah dipakai pada eksperimen terdahulu; watermark Google Earth pada contoh menunjukkan bahwa provenans citra harus diaudit, tidak boleh dianggap semua foto drone.

**Perbandingan terkontrol:** YOLO11n-seg pretrained COCO, 91 train / 20 val / 20 test, 2.619/451/668 polygon, batch 4, 12 epoch CPU, training 416 px; resolusi inference 416 dan confidence 0,55 dipilih hanya pada validation. AP dihitung dengan native mask IoU dan ranked AP 101 titik sebagaimana CrownTrace, maksimum 300 prediksi/citra; konfigurasi inference berbeda. YOLO count MAE 3,70, F1 mask@.50 82,42%. CrownTrace mask@.50 dari pengujian sebelumnya 92,84%. Anggaran training serta riwayat transfer berbeda; bukan klaim mengalahkan YOLO pada semua skenario atau evaluasi COCO resmi.

Selisih mask mAP50-95 sebesar 13.38 poin persentase, AP75 12.73 poin. Kedua model masih lemah pada batas tajuk ketat. Tidak memakai waktu inference dari evaluator lama sebagai perbandingan latensi karena termasuk oracle crop.

## 4. Referensi literatur (beda protokol)

| Referensi | Angka yang dilaporkan | Mengapa tidak otomatis sebanding |
|---|---|---|
| [Mask R-CNN Sembawa 2026](https://doi.org/10.3389/frsen.2026.1788857) | AP50 89,0%; AP75 80,9%; mAP50–95 69,6% | Multispektral, 95 pohon test blok F; bukan RGB Trees |
| [AIT Krabi 2026](https://github.com/Sai21112000/oil-palm-instance-segmentation) | Mean IoU YOLOv11l-seg 0,77, Mask R-CNN 0,712 | GSD 0,03–0,20 m; dataset dan definisi IoU berbeda |
| [YOLOv11 sensus 2026](https://garuda.kemdiktisaintek.go.id/documents/detail/6438008) | bbox F1 95,5% | Sensus dan bbox, bukan mask |

## 5. Keputusan

- CROPTD v3 adalah kandidat detektor satelit riset terkuat di benchmark ulang. Tidak dipromosikan sebagai segmenter.
- CrownTrace mask aktif dipertahankan; OAM tidak memenuhi test gate.
- Model external West Africa tidak dipromosikan; performa transfer ke Mendeley lebih rendah.
- Prioritas riset: gold polygon mahkota individu pada UAV dari lokasi independen dengan sumber dan hak jelas; sweep GSD pada validation, lalu test lapangan baru.

## 6. Latensi dan evaluasi ulang

Pengukuran ulang kedua model pada proses pembanding yang sama belum memiliki artefak final. Tidak menarik klaim kecepatan. AP yang sudah selesai di atas menggunakan split dan rumus ranked AP native yang sama.

## 7. Eksperimen contour160 dan keputusan promosi

Contour160: training 3 epoch selesai, 2.619 crop train / 404 matched validation, selected epoch 3. Validation crop selection 0.425433, mean IoU 70.47%, strict small IoU success 31.09%. Skor crop bukan AP end-to-end.

Evaluasi end-to-end tambahan tidak memiliki artefak final terverifikasi saat finalisasi, setelah pembatasan keamanan runtime terkait koneksi telemetry tak terotorisasi. Bobot contour160 disimpan sebagai eksperimen; tidak dipromosikan.

## 8. Uji alur WebGIS dan batas riset

- 20 test pemetaan, workspace, dan pengelolaan proyek lulus.
- Uji nyata PALANGKA_08.png: foto asli dan re-encode lossless berisi piksel sama menghasilkan masing-masing 7 kandidat dengan profil close_recall. Dua file masuk, 1 citra unik, 1 duplikat, 1 area dan total 7 kandidat. Ini uji konsistensi, bukan angka akurasi tanpa anotasi acuan.
- Deduplikasi berbasis piksel identik tidak menyamakan foto yang tampak mirip namun berbeda lokasi; foto overlap yang berbeda tetap perlu registrasi.
- Selanjutnya diperlukan anotasi polygon UAV sawit native berprovenans jelas di estate yang belum pernah dilihat; test yang digunakan berkali-kali tidak lagi dapat mengesahkan klaim generalisasi independen.
- Model WebGIS tetap model teruji sebelumnya. CROPTD v3 hanya kandidat deteksi, belum memiliki mask native. Diagnosis sehat/sakit tidak dapat disimpulkan dari label visual saja.

## 9. Bukti reprodusibel

| Eksperimen | Artefak |
|---|---|
| CROPTD transfer | [test.json](Arsip/20261130_CROPTD_transfer_v2/test.json) dan [test v3](Arsip/20261130_CROPTD_appearance_v3/test.json) |
| West Africa | [test.json](Arsip/20261130_WestAfrica_full_test/test.json) |
| OAM transfer | [summary.json](Arsip/20261130_OAM_mask_end_to_end_v2/summary.json) |
| YOLO11n-seg | [summary.json](Arsip/20261201_YOLO11n_seg_baseline/summary.json), [results.csv](Arsip/20261201_YOLO11n_seg_baseline/train/results.csv), checkpoint train/weights/best.pt |
| Contour160 | [training.json](Arsip/20261201_native_contour160/training.json) |
| Uji foto identik | [test.json](Arsip/20261201_pixel_identity_regression/test.json) |

## Audit failure baru (1 Desember 2026)

Lihat [AUDIT.md](Arsip/20261201_unseen_photo_failure/AUDIT.md) untuk 7 model pada dua foto unik pengguna, subset validasi 4 domain, dan regresi WebGIS aktual. Fallback citra baru kini generalis class-agnostic, bukan MOPAD. Kenaikan jumlah kandidat 21/48 menjadi 39/72 bukan bukti jumlah benar; cakupan pusat diagnostik jauh lebih baik (5/38 ke 37/38, 33/63 ke 52/63). YOLO26n official serta dataset empat domain terverifikasi siap, training belum menghasilkan skor karena telemetry eksternal ditolak.

## Seleksi pretrained model (1 Desember 2026)

[Komparasi lengkap & sumber bobot](Arsip/20261201_pretrained_model_selection/MODEL_SELECTION.md). SawitGuard YOLO12n fold0 macro F1 32,69%, Peru warm model 45,50%, General Recall 64,3% pada 48 citra validasi empat domain.

## 3 Desember 2026 — YOLO26s-seg pada mask sawit native

| Model | AP50 mask | AP75 mask | mAP50–95 mask | MAE jumlah per citra |
|---|---:|---:|---:|---:|
| CrownTrace kontur detail | 93,82% | 14,59% | 37,10% | — |
| YOLO11n-seg, 12 epoch | 79,60% | 1,86% | 23,71% | 3,70 |
| YOLO26s-seg, 7 epoch | 79,70% | 2,86% | 21,36% | 4,80 |

Ketiganya menggunakan uji eksploratif Trees v3 dengan 20 citra dan 668 poligon. YOLO26s-seg memakai 91 citra train dan 20 validation, seed 30112026, input 416 px, batch 4, dan CPU. Bobot terbaik dipilih oleh fitness validasi Ultralytics. Evaluator mask native memilih resolusi dari kandidat 416 dan 640 px menggunakan AP75 validasi. Ambang 0,55 dipilih memakai F1 mask IoU 0,50 dan MAE hitungan sebagai pemecah seri. Evaluasi menghasilkan 594 prediksi pada ambang itu, precision mask50 83,84%, recall mask50 74,55%, dan strict recall75 10,03%. Riwayat serta anggaran pelatihan ketiga model berbeda.

Profil CrownTrace detail memimpin AP75 dan mAP50–95 pada uji ini. RF-DETR-Seg Medium memiliki bobot COCO lokal. Benchmark mask sawit menunggu runtime Transformers yang mendukung varian tersebut.

Artefak YOLO26s-seg: [summary.json](Arsip/20261203_YOLO26s_seg/offline/summary.json), [hasil per epoch](Arsip/20261203_YOLO26s_seg/offline/train/results.csv), dan [checkpoint](Arsip/20261203_YOLO26s_seg/offline/train/weights/best.pt).

## Profil untuk inspeksi multitemporal

Lima konfigurasi CrownTrace diuji memakai jalur inferensi GeoTIFF yang sama dengan WebGIS, termasuk checkpoint kontur 160 px dengan detektor yang sama seperti CrownPrompt Fast. Model menghasilkan mask pada ambang operasional masing-masing, kemudian mask dicocokkan terhadap poligon native Trees v3. Seleksi memakai AP75 pada 20 citra validasi (451 poligon). Jika AP75 sama, pilih profil dengan F1 kecocokan mask tertinggi antara citra asli dan salinan yang dicerahkan 12%.

| Profil | AP75 validasi | mAP50–95 validasi | F1 kecocokan ulang |
|---|---:|---:|---:|
| CrownPrompt Fast | **19,40%** | 33,90% | 97,61% |
| CrownTrace General Recall | 18,13% | 31,82% | 97,81% |
| CrownPrompt Detail | 18,05% | 34,94% | 97,61% |
| CrownPrompt 160 px | 15,07% | 33,12% | 97,61% |
| CrownTrace MOPAD Recall | 0,00% | 0,03% | 77,98% |

Setelah seleksi validasi, CrownPrompt Fast dibandingkan dengan General Recall pada 20 citra uji yang memuat 668 poligon.

| Profil | AP75 uji | mAP50–95 uji | F1 kecocokan ulang | Pergeseran median luas | Pasangan melampaui ambang perubahan 25% |
|---|---:|---:|---:|---:|---:|
| CrownPrompt Fast | **13,02%** | **34,11%** | 98,62% | 2,34% | 5 dari 678 |
| CrownTrace General Recall | 12,88% | 29,85% | 98,49% | 2,36% | 3 dari 752 |

CrownPrompt Fast dipilih sebagai profil persiapan **Inspeksi multitemporal**. Kasus yang melampaui 25% pada citra yang sama memperlihatkan bahwa perubahan pencahayaan sendiri bisa memicu kandidat inspeksi. F1 kecocokan ulang dan pergeseran luas hanya mengukur perubahan kecerahan yang disimulasikan. Kinerja pada penerbangan berbeda, termasuk pengaruh registrasi dan tinggi terbang, memerlukan pasangan survei independen. [Hasil lengkap](Multitemporal/contour160_comparison.json).

Reproduksi dari folder `Sistem` dengan `..\.venv\Scripts\python.exe -m research.benchmark_temporal_profiles --contour160 ../Hasil/Arsip/20261201_native_contour160/mask.pth --output <hasil-baru.json>`. Jalur ini menggunakan deteksi, penyatuan tile dan mask dari pipeline survei, sehingga angkanya perlu dibaca sesuai protokol ini.
