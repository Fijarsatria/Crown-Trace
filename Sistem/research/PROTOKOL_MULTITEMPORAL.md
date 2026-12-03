# Peta perubahan tajuk dan inspeksi berbatas waktu

Pertanyaan risetnya adalah apakah prioritas berbasis perubahan tajuk dan biaya kunjungan meningkatkan jumlah kasus lapangan yang berhasil diperiksa dalam satu giliran. Hasil yang dinilai meliputi kualitas mask, keandalan pencocokan pohon antartanggal, ketepatan penandaan perubahan, serta manfaat rute bagi petugas.

## Alur WebGIS

1. Proses dua ortomosaik GeoTIFF dari kebun yang sama dan tanggal berbeda. Tombol **Siapkan GeoTIFF** memilih profil **Inspeksi multitemporal · CrownPrompt Fast** di ruang analisis. Pakai profil dan versi segmenter yang sama untuk kedua tanggal, lalu cek keselarasan pada titik tetap di blok tersebut.
2. Buka **Rencanakan inspeksi**. Pilih area tiap tanggal dari proyek GeoTIFF yang sudah tersimpan. Untuk data eksternal, unggah poligon tajuk dan polygon cakupan observasi atau grid tiap tanggal. Ekspor `coverage.geojson` CrownTrace memuat sel yang memiliki piksel kosong. Untuk masukan cakupan, gunakan `grid.geojson`.
3. Tambahkan jaringan jalur sebagai satu FeatureCollection WGS84 berisi LineString atau MultiLineString dan satu Point untuk pos. Garis yang bersambung harus berbagi titik simpul. Pos harus berada pada simpul dengan toleransi 0,5 m. Jika berkas jalur belum tersedia, gunakan daftar berdasarkan blok dan skor. Nilai blok dibaca dari atribut `block` pada layer tajuk.
4. Masukkan waktu giliran, perkiraan laju jalan, dan waktu inspeksi per tajuk. ID tajuk awal yang ditetapkan wajib mendapat prioritas saat dapat dimasukkan ke anggaran. Halaman menyebutkan ID wajib yang belum terjadwal. Durasi mencakup perjalanan dari jalur ke tajuk dan kembali, serta perjalanan pulang ke pos.
5. Pilih **Catat hasil** pada tabel tajuk atau urutan kunjungan. Simpan temuan dan bukti atau kondisi lapangan. Masukkan durasi kerja serta waktu berjalan aktual untuk strategi yang dijalankan. Dari **Rencana tersimpan**, buka lagi rencana untuk melihat temuan per pohon dan melanjutkan pemeriksaan.
6. Ekspor GeoJSON untuk membuka titik perubahan, status verifikasi dan rute di QGIS. **Unduh log inspeksi** menyertakan log per strategi, revisi, dan data pengambilan sampel.

## Inventaris dan rancangan giliran

Prediksi dari citra tetap tersimpan bersama hasil observasi lapangan. Inventaris menampilkan status menunggu, terkonfirmasi, tidak berubah, belum pasti, sulit dijangkau, atau temuan bertentangan. Perubahan pengaturan rute pada pasangan layer dan radius cocok yang sama membawa status inventaris sebelumnya. Durasi dan temuan untuk menilai strategi tetap terkait dengan batas satu rencana dan satu strategi. Buat rencana baru untuk ulangan.

Untuk praktik kebun saat ini, petugas mengikuti prosedur rutinnya, kemudian mencatat tajuk yang diperiksa pada strategi **Praktik kebun saat ini**. Untuk strategi rute, simpan daftar sebelum pelaksanaan dan catat penyimpangan dari daftar. Tetapkan ID kasus penting sebelum giliran. Alokasikan blok atau giliran yang setara dan acak urutan strategi jika memungkinkan. Upayakan pemeriksa yang memberi keputusan lapangan tidak mengetahui skor algoritme. Siapkan bukti pembanding dari kedua tanggal, terutama jika perubahan lama sulit dikonfirmasi dari satu kunjungan.

### Perhitungan utama

- **Temuan per jam** adalah jumlah tajuk berbeda dengan perubahan terkonfirmasi selama strategi tersebut dibagi total menit kerja aktual lalu dikali 60. Total waktu mencakup berjalan dan pemeriksaan. Gunakan total giliran setelah pencatatan lengkap.
- **Kasus penting terlewat** adalah ID wajib dengan perubahan yang sudah terkonfirmasi di inventaris tetapi belum terkonfirmasi dalam giliran strategi tersebut. Kasus wajib yang belum punya keputusan lapangan konsisten dihitung terpisah.
- **Audit luar daftar** memakai undian deterministik berdasarkan seed di antara seluruh tajuk yang tidak ada di rute strategi. Simpan seed sebelum audit, bersama ukuran populasi dan daftar sampel. Catat perubahan yang terkonfirmasi, tidak berubah, tidak terjangkau, dan belum pasti. Audit berjalan di luar giliran dan temuan audit dilaporkan tersendiri.

## Cara menghitung

- **Pencocokan.** Tajuk diproyeksikan ke CRS meter lokal. Setiap pasangan harus menjadi satu-satunya kandidat dalam radius pada kedua arah. Ambiguitas tetap terlihat untuk peninjauan. Sel grid parsial dan lubang poligon dikeluarkan dari area teramati. Status cakupan diukur pada pusat tajuk, sehingga tajuk di tepi cakupan masih memerlukan tinjauan.
- **Perubahan.** Bawaan radius 2,5 m dan ambang perubahan luas absolut 25%. Tajuk hilang berarti belum ditemukan pasangan pada cakupan yang dinilai. Tajuk baru ditampilkan sebagai kandidat. Ambang permulaan perlu dikalibrasi memakai survei berulang dan galat registrasi kebun.
- **Prioritas.** Tajuk yang belum terlihat memiliki skor 1. Perubahan luas diberi skor sesuai besarnya proporsi perubahan absolut sampai 1. Strategi waktu menilai skor per menit tambahan, termasuk dampak waktu kembali ke pos. Strategi pembanding memakai skor mentah dan anggaran yang sama. Kontrol tanpa filter cakupan menunjukkan pengaruh area yang tidak teramati.
- **Rute.** Jarak menggunakan lintasan terpendek sepanjang jaringan dari pos dan singgahan. Bawaan akses dari jalur ke pusat tajuk adalah maksimal 12 m. Algoritme greedy menghasilkan rute yang memenuhi anggaran. Hambatan fisik dan waktu nyata masih perlu diuji di kebun.

## Simulasi perangkat lunak

| Strategi | Kunjungan | Durasi total | Catatan |
|---|---:|---:|---|
| Skor prioritas | 1 | 12,33 menit | Memilih kandidat berprioritas tinggi yang jauh |
| Prioritas per menit | 4 | 11,18 menit | Mengunjungi empat kasus berdekatan |
| Kontrol tanpa filter cakupan | 4 | 10,65 menit | Satu kunjungan menuju area tanpa cakupan memadai |

Gunakan tombol **Lihat simulasi** untuk mereproduksi hasil sintetis. Pembanding lapangan memerlukan data dua tanggal dan log inspeksi.

Uji integrasi tambahan membaca 440 poligon tajuk dan 12 sel grid dari keluaran pipeline GeoTIFF contoh. Satu poligon sengaja dihapus pada salinan layer tanggal kedua. Sistem memberi status belum terlihat dan menambahkan kunjungan pada rute 4,45 menit dengan jalur simulasi.

## Desain pengujian lapangan

| Tahap | Data acuan | Metrik |
|---|---|---|
| Segmentasi | Poligon tajuk lengkap dari kebun independen yang sudah ditinjau | Mask AP75, mAP50–95, bias hitungan per blok, recall per ukuran tajuk |
| Registrasi dan kecocokan | Titik kontrol dan ID pohon yang konsisten antartanggal | Galat posisi dalam meter, precision/recall kecocokan, proporsi ambigu |
| Perubahan | Poligon dua tanggal, area tampak yang diaudit, pemeriksaan lapangan pada kasus terpilih | Galat perubahan luas, precision/recall kandidat, false alarm di batas cakupan |
| Rute | Jalur yang dilalui dan log waktu petugas | Kasus terkonfirmasi per giliran, skor prioritas tercakup, durasi aktual dan penyimpangan estimasi |

Bagi train, validation dan test menurut kebun atau penerbangan sebelum tiling. Kalibrasi radius pencocokan dan ambang perubahan dari data validasi yang menyertakan variasi GSD dan registrasi. Untuk pengujian rute, bandingkan skor mentah, tetangga terdekat, serta prioritas per menit pada jaringan dan anggaran yang sama. Jika kandidat sedikit, gunakan solusi eksak sebagai batas atas. Laporkan hasil per blok beserta interval ketidakpastian. Penyebab biologis perubahan memerlukan observasi lapangan.

## Pemilihan model

CrownPrompt Fast memimpin AP75 validasi di antara lima konfigurasi pada jalur inferensi GeoTIFF, dan dipilih untuk persiapan survei multitemporal. Pada uji eksploratif, AP75 operasionalnya adalah 13,02% dan mAP50-95 adalah 34,11%. Uji kestabilan pada citra yang sama dengan kecerahan dinaikkan 12% menghasilkan median perubahan luas 2,34% di antara mask yang cocok. Uji ini mengisolasi pencahayaan. Pada kebun independen, ukur ulang stabilitas terhadap perubahan GSD, registrasi, dan waktu akuisisi. YOLO26s-seg dan YOLO11n-seg tersedia sebagai baseline transfer pada protokol sebelumnya. [Hasil benchmark](../../Hasil/Multitemporal/contour160_comparison.json).
