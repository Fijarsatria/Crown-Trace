# Benchmark multitemporal

Lima konfigurasi dibandingkan pada jalur inferensi GeoTIFF yang sama. Model dipilih menurut AP75 validasi pada 20 citra dan 451 poligon. CrownPrompt Fast mendapat **19,40%**, nilai tertinggi pada tahap seleksi.

| Profil pada uji | AP75 mask | mAP50–95 mask | Median perubahan luas pada uji pencahayaan |
|---|---:|---:|---:|
| CrownPrompt Fast | 13,02% | 34,11% | 2,34% |
| CrownTrace General Recall | 12,88% | 29,85% | 2,36% |

Set uji memuat 20 citra dan 668 poligon Trees v3. Uji pencahayaan membandingkan tiap citra dengan salinan yang dicerahkan 12%. Perbandingan antar-penerbangan memerlukan survei kebun yang independen dan registrasi yang diperiksa.

[Hasil terperinci dalam JSON](contour160_comparison.json) · [Protokol multitemporal](../../Sistem/research/PROTOKOL_MULTITEMPORAL.md)
