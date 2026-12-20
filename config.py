# =====================================================================
#  KONFIGURASI KAMERA TRACKING DAUN (Raspberry Pi 3B+, Logitech C270, 2 servo pan-tilt)
#  Proyek terpisah dari robot_daun: tidak ada motor DC, hanya kamera + 2 servo.
#  TANPA SISTEM KENDALI: tidak ada P / PI / PID. Servo hanya bergerak LANGKAH TETAP ke arah daun.
# =====================================================================

# --- Kamera
CAMERA_INDEX = 0
FRAME_W, FRAME_H = 320, 240    # YOLO memakai 320x320, jadi resolusi lebih besar tidak menambah ketelitian
CAMERA_FPS = 30

# --- Model YOLO (NCNN) — model yang sama dengan robot_daun (kelas: daun, mark)
# Ukuran input dibaca otomatis dari metadata.yaml model. Lebih cepat: export ulang persegi panjang
# (lihat README bagian "Mempercepat"), lalu ganti isi folder ini dengan hasil export.
MODEL_DIR = "models/daun_mark"
# Model KECIL khusus saat MENCARI daun (belum ada daun yang diikuti), mis. export imgsz=[192, 256].
# Begitu daun ketemu, tracking kembali memakai MODEL_DIR + template. None = selalu pakai MODEL_DIR.
MODEL_CARI_DIR = None          # contoh: "models/daun_192x256"
LABEL_TARGET = "daun"          # hanya kelas ini yang diikuti
CONF_MIN = 0.40                # deteksi dengan keyakinan di bawah ini diabaikan
THREADS = 4

# --- Servo (PWM hardware, aktifkan sekali: bash aktifkan_pwm_hw.sh lalu reboot)
SERVO_PAN_PIN  = 12            # servo BAWAH (geleng kiri-kanan) — GPIO 12 = pin fisik 32
SERVO_TILT_PIN = 13            # servo ATAS  (angguk naik-turun) — GPIO 13 = pin fisik 33
SERVO_MIN_PULSE = 0.0005       # 0.5 ms = sudut 0
SERVO_MAX_PULSE = 0.0025       # 2.5 ms = sudut 180

# Hasil kalibrasi robot_daun (19 Des 2026), dalam sudut SERVO 0..180.
# Posisi RUMAH = POSISI DEFAULT: servo ke sini saat program mulai & selesai, saat Pi menyala & sebelum Pi mati
# (servo_default.py + pasang_servo_default.sh), dan saat daun hilang.
PAN_RUMAH  = 115               # pan lurus ke depan
TILT_RUMAH = 180               # tilt datar (paling atas)
PAN_BATAS  = (60, 170)         # 60 = maks kiri, 170 = maks kanan
TILT_BATAS = (160, 180)        # 160 = menunduk 20 derajat, 180 = datar. Perlebar hanya setelah dicek braket tidak membentur
# Arah putar servo (hasil kalibrasi):
#   pan : sudut BERTAMBAH = kamera menoleh ke KANAN
#   tilt: sudut BERTAMBAH = kamera MENDONGAK (naik)
PAN_TAMBAH_KE_KANAN = True     # False kalau ternyata sudut bertambah = ke kiri
TILT_TAMBAH_KE_ATAS = True     # False kalau ternyata sudut bertambah = menunduk

# --- Cara mengikuti daun (tanpa sistem kendali)
# Daun di luar KOTAK TENGAH -> servo digeser LANGKAH_DERAJAT ke arah daun. Daun di dalam kotak -> servo diam.
# Besar langkah selalu sama, tidak bergantung seberapa jauh daun dari tengah (bukan pengendali P).
ZONA_TENGAH_X = 0.20           # lebar kotak tengah = 20 % lebar gambar (±10 % dari tengah)
ZONA_TENGAH_Y = 0.25           # tinggi kotak tengah = 25 % tinggi gambar
LANGKAH_DERAJAT = 3            # derajat servo per langkah
JEDA_SETELAH_GERAK_S = 0.15    # tunggu servo berhenti sebelum frame berikutnya dipakai (gambar tidak blur / basi)
HILANG_KE_RUMAH_S = 5.0        # daun tidak terlihat selama ini -> kamera kembali ke posisi rumah. 0 = tetap diam

# --- YOLO tidak di setiap frame: di antaranya daun diikuti dengan TEMPLATE MATCHING (pelacak.py)
PAKAI_TEMPLATE = True          # False = YOLO di setiap frame (seperti versi pertama)
YOLO_SETIAP_N = 4              # YOLO dijalankan ulang paling lambat tiap N frame (memperbarui template)
TEMPLATE_SKOR_MIN = 0.55       # kemiripan minimum (0..1). Kurang dari ini -> daun dianggap hilang -> YOLO lagi
TEMPLATE_RADIUS_PX = 40        # daun dicari sejauh ini (piksel) di sekitar posisi terakhir. Langkah servo 3° ≈ 18 px
TEMPLATE_UKURAN_MIN = 12       # kotak daun lebih kecil dari ini (piksel) -> tidak dilacak, YOLO tiap frame
# YOLO di THREAD TERPISAH: loop utama tidak menunggu YOLO (±400 ms di Pi 3). Template matching + servo tetap
# jalan di setiap frame, YOLO memperbarui template di belakang. Butuh PAKAI_TEMPLATE = True.
# False = cara lama (loop berhenti selama YOLO jalan), untuk perbandingan di laporan.
YOLO_LATAR = True
