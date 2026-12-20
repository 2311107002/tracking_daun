# Kamera Tracking Daun — 2 servo pan-tilt, tanpa sistem kendali

Proyek terpisah dari `robot_daun`. Hanya webcam Logitech C270, YOLOv8n (model `daun_mark`, kelas `daun`), dan 2 servo.
Motor DC tidak dipakai. Tidak ada pengendali P / PI / PID.

## Cara kerja

```
 webcam ──► posisi daun ─┬─ template matching di SETIAP frame (beberapa ms)
                         └─ YOLO di thread terpisah (±400 ms di Pi 3), tidak ditunggu: hasilnya membuat template
                            baru dari frame lama tempat YOLO melihat daun, lalu template dicari di frame terbaru
        ──► di mana titik tengah daun terhadap KOTAK TENGAH?
                                                      kanan / kiri  -> servo pan  ±LANGKAH_DERAJAT
                                                      atas  / bawah -> servo tilt ±LANGKAH_DERAJAT
                                                      di dalam      -> servo diam (TERKUNCI)
 servo bergerak ──► tunggu JEDA_SETELAH_GERAK_S ──► frame berikutnya
 daun hilang > HILANG_KE_RUMAH_S ──► kembali ke posisi rumah (pan 115, tilt 180)
```

Besar langkah selalu sama (bawaan 3°), tidak bergantung seberapa jauh daun dari tengah. Karena itu tidak ada
penguatan (gain) yang perlu disetel. Kekurangannya: daun yang jauh dari tengah dikejar beberapa langkah kecil, dan
daun yang bergerak cepat bisa tertinggal. Ini bisa menjadi dasar pembanding kalau nanti ditambah pengendali P/PID.

## Wiring

| Fungsi | GPIO | Pin fisik |
|---|---|---|
| Servo bawah = pan (geleng) | 12 | 32 |
| Servo atas = tilt (angguk) | 13 | 33 |
| GND servo | — | GND mana pun (disatukan dengan GND regulator servo) |

Servo diberi daya dari regulator 5–6 V sendiri, **bukan dari pin 5V Pi**.

## Kalibrasi (sudah diisi di `config.py`, dari kalibrasi robot_daun 19 Des 2026)

| | Sudut servo |
|---|---|
| Pan lurus ke depan (rumah) | 115 |
| Pan batas | 60 (maks kiri) .. 170 (maks kanan) |
| Tilt datar (rumah) | 180 (paling atas) |
| Tilt batas | 160 (menunduk 20°) .. 180 |
| Arah | pan: sudut bertambah = ke kanan. tilt: sudut bertambah = mendongak |

Tilt hanya bisa bergerak 20° ke bawah dari datar dan tidak bisa mendongak (180 sudah ujung). Kalau braket
memungkinkan rentang lebih lebar, ubah `TILT_BATAS` setelah dicek pelan-pelan bahwa braket tidak membentur.

### Kalibrasi ulang: `kalibrasi_servo.py`

```bash
python kalibrasi_servo.py                 # buka http://<ip-pi>:8080
python kalibrasi_servo.py --tanpa-batas   # slider 0..180 untuk mencari batas baru (gerakkan pelan!)
```
Halaman browser menampilkan kamera langsung dengan garis bantu: **silang merah** = tengah gambar, garis abu-abu =
pembagi sepertiga, kotak putih = kotak tengah tracking. Di bawahnya ada slider dan tombol untuk pan dan tilt.

Urutan yang disarankan:
1. **Rumah**: geser pan sampai silang merah lurus ke depan robot/meja, geser tilt sampai garis mendatar merah sejajar
   horizon (atau pakai aplikasi waterpass di HP yang ditempel ke kamera), lalu tekan **jadikan RUMAH**.
2. **Batas**: jalankan dengan `--tanpa-batas`, geser servo pelan ke satu ujung sampai hampir membentur, mundur 2–3°,
   tekan **jadikan MIN** (atau MAX). Ulangi untuk ujung lain dan servo lain. Cek dengan tombol **sapu**.
3. **Arah**: tekan +5 dan lihat ke mana kamera bergerak, lalu tekan tombol arah yang sesuai (KANAN/KIRI, NAIK/TURUN).
4. **SIMPAN ke config.py** (cadangan otomatis `config.py.bak`). Program menolak menyimpan kalau posisi rumah di luar batas.

Perintah yang sama bisa diketik di terminal (`p 115`, `t -5`, `rumah`, `min p`, `max t`, `sapu p`, `arah p kanan`,
`hasil`, `simpan`, `lepas`, `q`). MIN/MAX/RUMAH mencatat sudut tujuan, yaitu angka yang tampil di slider.

### Posisi default otomatis (pan 115 | tilt 180)

Posisi default = posisi rumah (`PAN_RUMAH`, `TILT_RUMAH` di `config.py`). Servo kembali ke sini:
- saat `tracking_daun.py` / `kalibrasi_servo.py` **mulai**, dan saat **selesai**, baik lewat Ctrl+C, `kill`,
  SSH terputus, maupun Pi dimatikan;
- setiap **Raspberry Pi menyala** dan sesaat **sebelum Pi mati**, setelah dipasang sekali:
```bash
bash pasang_servo_default.sh          # pasang (langsung dijalankan sekali)
bash pasang_servo_default.sh hapus    # hapus
python3 servo_default.py              # manual: ke posisi default sekarang
```
Setelah posisi default diubah (misalnya lewat **jadikan RUMAH** di kalibrasi), layanan otomatis langsung memakai
nilai baru, tidak perlu dipasang ulang. Kalau folder proyek dipindah atau diganti nama, jalankan
`bash pasang_servo_default.sh` sekali lagi dari folder yang baru.

## Menjalankan

```bash
# sekali saja (lewati kalau sudah pernah dijalankan untuk robot_daun di Pi yang sama)
bash aktifkan_pwm_hw.sh && sudo reboot

# setiap kali
sudo systemctl stop robot 2>/dev/null      # kalau mode otomatis robot_daun aktif (kamera & servo bentrok)
source ~/robot_env/bin/activate            # venv yang berisi ncnn (dari setup robot_daun)
cd ~/tracking_daun
python kamera.py                           # cek webcam & FPS
python tracking_daun.py                    # buka http://<ip-pi>:8080 di laptop/HP satu WiFi
```

| Opsi | Fungsi |
|---|---|
| `--show` | jendela kamera di layar Pi (monitor / VNC) |
| `--dummy` | servo tidak digerakkan, untuk mengecek arah perintah di layar dulu |
| `--source video.mp4` | uji dari file video (servo otomatis dummy) |
| `--stream 0` | tanpa halaman browser |

Tampilan: kotak putih = kotak tengah (hijau saat daun terkunci). Kotak daun **hijau** = posisi dari YOLO,
**biru muda** = posisi dari template matching. Titik merah = titik tengah daun. Baris atas menampilkan FPS
(frame yang benar-benar diproses per detik) dan waktu YOLO per deteksi. Status `MENGIKUTI`, `TERKUNCI`, `DI BATAS SERVO`, atau `MENCARI`. Setiap frame tercatat di
`log_tracking.csv` (sudut servo, posisi daun, sumber YOLO/TEMPLATE, langkah, FPS) untuk laporan.

## Pengaturan di `config.py`

| Parameter | Bawaan | Efek |
|---|---|---|
| `LANGKAH_DERAJAT` | 3 | lebih besar = mengejar lebih cepat, tapi bisa bolak-balik melewati daun |
| `ZONA_TENGAH_X` / `_Y` | 0.20 / 0.25 | kotak lebih besar = servo lebih tenang, daun tidak tepat di tengah |
| `JEDA_SETELAH_GERAK_S` | 0.25 | lebih besar = gerak lebih tersendat tapi gambar pasti tajam |
| `CONF_MIN` | 0.40 | naikkan kalau kamera mengikuti benda yang bukan daun |
| `HILANG_KE_RUMAH_S` | 5 | 0 = kamera tetap diam di posisi terakhir saat daun hilang |
| `PAKAI_TEMPLATE` | True | False = YOLO di setiap frame (lebih lambat, untuk perbandingan di laporan) |
| `YOLO_LATAR` | True | YOLO di thread terpisah, loop tidak menunggu YOLO. False = cara lama (berhenti tiap YOLO) |
| `YOLO_SETIAP_N` | 4 | hanya untuk `YOLO_LATAR = False`: YOLO tiap N frame |
| `TEMPLATE_SKOR_MIN` | 0.55 | naikkan kalau kotak biru muda menempel ke benda lain; turunkan kalau sering hilang |
| `TEMPLATE_RADIUS_PX` | 40 | perbesar kalau daun bergerak cepat atau `LANGKAH_DERAJAT` dinaikkan |

Kalau kamera bergerak **menjauhi** daun: ubah `PAN_TAMBAH_KE_KANAN` atau `TILT_TAMBAH_KE_ATAS` menjadi `False`.

## Mempercepat (FPS)

**1. Pastikan Pi tidak diperlambat.** Jalankan di terminal SSH kedua **saat program sedang jalan**:
```bash
watch -n1 'vcgencmd measure_clock arm; vcgencmd measure_temp; vcgencmd get_throttled'
```
Frekuensi harus sekitar 1400000000 (1,4 GHz), dan `throttled` angka belakangnya harus 0 (`0x...0`).
Angka depan (`0x50000`, `0xd0000`) berarti pernah diperlambat sejak menyala:
`0x10000` = tegangan kurang, `0x40000` = diperlambat, `0x80000` = suhu di atas batas lunak (±60 °C di Pi 3B+).
Solusinya: buck 5,1 V yang kuat dengan kabel pendek dan tebal, heatsink, dan kipas.

**2. Model persegi panjang (tanpa kehilangan akurasi).** Webcam 4:3 (320×240) tapi model 320×320, jadi seperempat
input hanya bingkai abu-abu. Export ulang di Colab dari `best.pt` hasil training:
```python
from ultralytics import YOLO
model = YOLO("/content/runs/detect/train/weights/best.pt")   # sesuaikan lokasi best.pt
model.export(format="ncnn", imgsz=[256, 320])   # [tinggi, lebar]: beban -20 %, deteksi sama
# model.export(format="ncnn", imgsz=[192, 256]) # beban -50 %, daun kecil/jauh lebih sering terlewat
```
```bash
!cd /content/runs/detect/train/weights && zip -r best_ncnn_model.zip best_ncnn_model
```
Unduh zip-nya, salin isi folder (`model.ncnn.param`, `model.ncnn.bin`, `metadata.yaml`) ke folder baru di Pi,
misalnya `models/daun_256x320`, lalu ubah `MODEL_DIR = "models/daun_256x320"` di `config.py`. Ukuran input dibaca
otomatis dari `metadata.yaml` (terminal mencetak `Model input 256x320`). Model lama tetap ada untuk perbandingan.
Model yang sekarang **tidak bisa** diberi input persegi panjang tanpa export ulang (ukurannya terkunci 320×320).

**3. Model kecil khusus saat MENCARI.** Saat mencari, belum ada daun untuk template, jadi YOLO jalan di setiap
frame dan FPS sama dengan kecepatan YOLO. Export satu model lagi yang lebih kecil, khusus untuk mencari:
```python
model.export(format="ncnn", imgsz=[192, 256])   # simpan ke models/daun_192x256
```
lalu isi `MODEL_CARI_DIR = "models/daun_192x256"` di `config.py`. Saat mencari dipakai model kecil (kotak hijau
bertulisan "model cari"). Begitu daun ketemu, tracking kembali ke `MODEL_DIR` + template. Baris atas layar
menampilkan waktu kedua model: `YOLO ... ms, cari ... ms`. Kalau daun kecil/jauh sering tidak ketemu saat mencari,
pakai `[224, 288]` sebagai jalan tengah.

**4. YOLO di thread terpisah** (`YOLO_LATAR = True`). Loop utama tidak lagi berhenti ±400 ms setiap YOLO jalan:
template matching dan servo tetap jalan di setiap frame, YOLO memperbarui template di belakang. Model memakai
`THREADS - 1` thread supaya satu core CPU tersisa untuk kamera dan servo. Di simulasi (YOLO 400 ms, daun bergerak
8°/s): 3,8 -> 16 frame/s, jeda terpanjang 585 -> 184 ms, kamera tertinggal rata-rata 6,1° -> 4,8°.
Saat MENCARI (belum ada daun) tetap harus menunggu YOLO menemukan daun; untuk itu pakai model cari (nomor 3).

**5. Template matching** sudah aktif (`PAKAI_TEMPLATE = True`). Untuk laporan, bandingkan FPS dan waktu daun
terkunci antara `PAKAI_TEMPLATE = True` dan `False` dari `log_tracking.csv`.
