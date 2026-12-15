# SIM Proyek PERT–CPM–Gantt (UAS Teknik Pemodelan & Simulasi)
Studi kasus: **Pengembangan SIM Puskesmas Digital** (14 aktivitas, A–N).

## Menjalankan
```
pip install -r requirements.txt
streamlit run app.py
python -m pytest tests -q      # pengujian otomatis
```
## Struktur
- `app.py` – antarmuka (10 menu: Dashboard, Manajemen Proyek, Data Aktivitas, **Jaringan Proyek**, Analisis CPM … Laporan; Jaringan Proyek berada tepat di bawah Data Aktivitas; Analisis CPM memuat 2 diagram jaringan ES–EF dan LS–LF); menu *Data Aktivitas* untuk melihat, menambah, mengubah, dan menghapus aktivitas + Edit massal
- `netviz.py` – diagram jaringan AON simpul 4 kuadran (ES, EF, LS, LF; ID & durasi di tengah) seperti materi
- `core.py` – algoritma CPM, PERT, validasi (siklus, durasi negatif, predecessor), pengelolaan aktivitas (tambah/ubah/hapus dengan validasi & cascade), simulasi, perbandingan
- `data/sample_project.json` – data proyek (bisa diganti/di-load dari menu Manajemen Proyek)
- `tests/test_core.py` – validasi vs. perhitungan manual (contoh materi RS = 15 hari; kasus ini = 29 hari)

## Hasil manual (pembanding)
CPM: durasi 29, jalur kritis A→B→E→I→J→K→M→N. PERT: TE=30,33; Var=2,111; σ=1,453; Z(32)=1,147; P≈87,4%.
Simulasi (hanya waktu mulai yang ditunda, durasi aktivitas tetap): S1 Tunda aktivitas non-kritis (masih dalam slack): G ditunda 2 hari (slack 3) → tetap 29, jalur kritis tetap. S2 Tunda aktivitas non-kritis (melebihi slack): G ditunda 5 hari (kelebihan 2 hari) → 31, jalur kritis pindah ke G→H→K→M→N. S3 Tunda aktivitas kritis: I ditunda 3 hari (slack 0) → 32, jalur kritis I→J→K→M→N.
Catatan: ubah nama kelompok/studi kasus sesuai kelompok; setiap kelompok harus berbeda.

## Fitur tambahan: Analisis Slack & Gantt ES–EF / LS–LF
- Menu **Analisis Slack** (tabel ES/EF/LS/LF/Slack + kolom Dalam Jalur Kritis, jaringan AON dengan label "Slack = n", tema pink sistem): tabel slack (LS−ES dan LF−EF + langkah hitung), diagram jalur slack (batang arsir = slack jalur), rentang slack per aktivitas, interpretasi, ekspor CSV.
- Menu **Gantt Chart**: dua chart, yaitu Gantt ES–EF (tercepat, pink) dan Gantt LS–LF (terlambat, ungu), skala sumbu sama.
- Tampilan Gantt: sumbu waktu di atas dengan garis grid tiap satuan, label durasi (mis. "3 hr") di dalam batang, dan legenda Jalur kritis / Non-kritis di bawah.
- `core.slack_paths()` mencacah semua jalur & slack jalur (diuji: slack aktivitas = slack jalur terkecil yang melewatinya).

## Menu Simulasi & Laporan
- **Simulasi**: S1 tunda aktivitas non-kritis (masih dalam slack), S2 tunda aktivitas non-kritis (melebihi slack), S3 tunda aktivitas kritis. Yang diubah hanya waktu mulai; durasi semua aktivitas tetap. Input berupa jumlah hari dengan batas otomatis (S1 ≤ slack, S2 > slack). Menampilkan metrik, penjelasan mengapa durasi proyek berubah/tidak, kolom "Yang berubah" vs "Yang tidak berubah", tabel ES/EF/LS/LF/slack awal vs simulasi, Gantt awal dan hasil, serta PERT ulang.
- **Laporan** (`report.py`): disusun otomatis dari hasil analisis yang sedang aktif (bukan diketik ulang), berisi 9 bagian: informasi proyek, daftar aktivitas & predecessor, hasil CPM, hasil PERT, jalur kritis, Gantt Chart, hasil simulasi (3 skenario + penjelasan berubah/tidak berubah), perbandingan jadwal awal vs simulasi, serta kesimpulan & rekomendasi. Ekspor: **PDF** (dengan Gantt Chart), **Excel** (banyak sheet), **CSV** (gabungan semua bagian), dan Markdown.
