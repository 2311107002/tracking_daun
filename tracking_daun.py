"""
KAMERA TRACKING DAUN — webcam + YOLOv8n (NCNN) + 2 servo pan-tilt. TANPA SISTEM KENDALI (tanpa P / PI / PID).

Cara kerja tiap frame:
  1. Mencari posisi daun:
       - YOLO menemukan daun (kalau ada beberapa: yang paling dekat ke posisi daun sebelumnya, atau yang terbesar).
       - Di antara deteksi YOLO, daun diikuti dengan TEMPLATE MATCHING (pelacak.py, beberapa ms saja).
       - YOLO_LATAR = True (bawaan): YOLO jalan di thread terpisah (yolo_latar.py), loop utama TIDAK menunggu.
         Hasil YOLO (dari frame ±400 ms lalu) membuat template dari frame lama itu, lalu template dicari di frame
         terbaru. YOLO_LATAR = False: YOLO tiap YOLO_SETIAP_N frame, loop berhenti selama YOLO jalan.
  2. Titik tengah daun dibandingkan dengan KOTAK TENGAH gambar (ZONA_TENGAH_X / _Y di config.py):
       daun di kanan kotak -> servo pan  digeser LANGKAH_DERAJAT ke kanan
       daun di kiri  kotak -> servo pan  digeser LANGKAH_DERAJAT ke kiri
       daun di atas  kotak -> servo tilt digeser LANGKAH_DERAJAT ke atas
       daun di bawah kotak -> servo tilt digeser LANGKAH_DERAJAT ke bawah
       daun di dalam kotak -> servo DIAM (daun "terkunci" di tengah)
     Besar langkah selalu sama, tidak bergantung jarak daun dari tengah.
  3. Setelah servo bergerak, program menunggu JEDA_SETELAH_GERAK_S dan hanya memakai frame yang diambil sesudahnya.
  4. Daun hilang lebih dari HILANG_KE_RUMAH_S detik -> kamera kembali ke posisi rumah (pan 115, tilt 180).

  python tracking_daun.py                 # lihat di browser: http://<ip-pi>:8080
  python tracking_daun.py --show          # jendela di layar Pi (monitor / VNC)
  python tracking_daun.py --dummy         # servo tidak digerakkan (cek kamera + YOLO + arah perintah saja)
  python tracking_daun.py --source v.mp4 --dummy   # uji dari file video
Berhenti: Ctrl+C (servo kembali ke posisi rumah). Semua langkah tercatat di log_tracking.csv.
"""
import argparse
import csv
import os
import signal
import time
from pathlib import Path

import cv2

import config as C
from deteksi import NcnnYolo
from kamera import Kamera
from pelacak import PelacakTemplate
from yolo_latar import YoloLatar
from servo import PanTilt

HERE = Path(__file__).resolve().parent


def _berhenti_rapi(*_):
    """SIGTERM (Pi dimatikan / kill) atau SIGHUP (SSH terputus) diperlakukan seperti Ctrl+C:
    blok finally tetap jalan -> servo kembali ke posisi default sebelum program selesai."""
    raise KeyboardInterrupt


signal.signal(signal.SIGTERM, _berhenti_rapi)
signal.signal(signal.SIGHUP, _berhenti_rapi)


def pilih_daun(dets, id_daun, box_lama=None):
    """Daun yang diikuti: paling dekat ke posisi daun sebelumnya (supaya tidak lompat ke daun lain),
    atau kotak terbesar (paling dekat ke kamera) kalau belum ada daun yang diikuti. None kalau tidak ada."""
    daun = [d for d in dets if d[0] == id_daun and d[1] >= C.CONF_MIN]
    if not daun:
        return None
    if box_lama is not None:
        bx, by = (box_lama[0] + box_lama[2]) / 2, (box_lama[1] + box_lama[3]) / 2
        return min(daun, key=lambda d: ((d[2] + d[4]) / 2 - bx) ** 2 + ((d[3] + d[5]) / 2 - by) ** 2)
    return max(daun, key=lambda d: (d[4] - d[2]) * (d[5] - d[3]))


def tentukan_langkah(daun, W, H):
    """(dpan, dtilt, keterangan). Langkah tetap ke arah daun; 0 kalau daun di dalam kotak tengah."""
    _, _, x1, y1, x2, y2 = daun
    cx, cy = (x1 + x2) / 2, (y1 + y2) / 2
    zx, zy = C.ZONA_TENGAH_X * W / 2, C.ZONA_TENGAH_Y * H / 2
    step = float(C.LANGKAH_DERAJAT)
    ke_kanan = step if C.PAN_TAMBAH_KE_KANAN else -step       # perubahan sudut servo pan untuk menoleh ke kanan
    ke_atas = step if C.TILT_TAMBAH_KE_ATAS else -step        # perubahan sudut servo tilt untuk mendongak
    dpan = dtilt = 0.0
    ket = []
    if cx > W / 2 + zx:
        dpan = ke_kanan
        ket.append("kanan")
    elif cx < W / 2 - zx:
        dpan = -ke_kanan
        ket.append("kiri")
    if cy < H / 2 - zy:                                        # sumbu y gambar bertambah ke BAWAH
        dtilt = ke_atas
        ket.append("atas")
    elif cy > H / 2 + zy:
        dtilt = -ke_atas
        ket.append("bawah")
    return dpan, dtilt, ("daun di " + "-".join(ket)) if ket else "TERKUNCI di tengah"


def gambar(frame, daun, nama, pan, tilt, status, fps, sumber="YOLO", info_yolo=""):
    H, W = frame.shape[:2]
    s = 640 / W if W < 640 else 1.0
    if s != 1.0:
        frame = cv2.resize(frame, None, fx=s, fy=s, interpolation=cv2.INTER_LINEAR)
    h, w = frame.shape[:2]
    zx, zy = C.ZONA_TENGAH_X * w / 2, C.ZONA_TENGAH_Y * h / 2
    terkunci = status.startswith("TERKUNCI")
    cv2.rectangle(frame, (int(w / 2 - zx), int(h / 2 - zy)), (int(w / 2 + zx), int(h / 2 + zy)),
                  (0, 255, 0) if terkunci else (255, 255, 255), 2)
    cv2.drawMarker(frame, (w // 2, h // 2), (255, 255, 255), cv2.MARKER_CROSS, 16, 1)
    if daun is not None:
        _, conf, x1, y1, x2, y2 = daun
        x1, y1, x2, y2 = (int(v * s) for v in (x1, y1, x2, y2))
        col = (40, 200, 40) if sumber.startswith("YOLO") else (255, 200, 0)   # hijau = YOLO, biru muda = template
        cv2.rectangle(frame, (x1, y1), (x2, y2), col, 3)
        cv2.circle(frame, ((x1 + x2) // 2, (y1 + y2) // 2), 5, (0, 0, 255), -1)
        teks = {"YOLO": f"{nama} {conf:.2f}", "YOLO-CARI": f"{nama} {conf:.2f} (model cari)"}.get(
            sumber, f"{nama} (template {conf:.2f})")
        cv2.putText(frame, teks, (x1, max(14, y1 - 5)), cv2.FONT_HERSHEY_SIMPLEX, 0.55, col, 2, cv2.LINE_AA)
    cv2.rectangle(frame, (0, 0), (w, 56), (0, 0, 0), -1)          # pita gelap supaya teks terbaca
    for i, teks in enumerate([f"servo pan {pan:.0f}  tilt {tilt:.0f} | {fps:.1f} FPS | {info_yolo}", status]):
        cv2.putText(frame, teks, (8, 22 + 24 * i), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 255, 255), 1, cv2.LINE_AA)
    return frame


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--stream", type=int, default=8080, metavar="PORT", help="port halaman browser (0 = mati)")
    ap.add_argument("--show", action="store_true", help="jendela kamera di layar Pi (butuh monitor / VNC)")
    ap.add_argument("--dummy", action="store_true", help="servo tidak digerakkan")
    ap.add_argument("--source", default=None, help="file video untuk uji (default: webcam)")
    ap.add_argument("--log", default="log_tracking.csv")
    a = ap.parse_args()
    if a.show and not (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")):
        print("PERINGATAN: --show butuh layar (monitor/VNC). Pakai tampilan browser saja.")
        a.show = False

    stream = None
    if a.stream:
        from stream import MjpegStream
        stream = MjpegStream(a.stream)
        stream.status = "memuat model YOLO..."
    latar_aktif = bool(getattr(C, "YOLO_LATAR", False) and C.PAKAI_TEMPLATE)
    # YOLO di thread terpisah: sisakan 1 core CPU untuk kamera, template matching, dan servo
    threads = max(1, C.THREADS - 1) if latar_aktif else C.THREADS
    model = NcnnYolo(HERE / C.MODEL_DIR, threads)
    id_daun = next((k for k, v in model.names.items() if v == C.LABEL_TARGET), None)
    if id_daun is None:
        raise RuntimeError(f"Kelas '{C.LABEL_TARGET}' tidak ada di model (kelas: {list(model.names.values())})")
    # model kecil khusus saat MENCARI (belum ada daun yang diikuti). None = pakai model utama
    model_cari, id_cari = model, id_daun
    if getattr(C, "MODEL_CARI_DIR", None):
        if (HERE / C.MODEL_CARI_DIR / "model.ncnn.param").exists():
            model_cari = NcnnYolo(HERE / C.MODEL_CARI_DIR, threads)
            id_cari = next((k for k, v in model_cari.names.items() if v == C.LABEL_TARGET), None)
            if id_cari is None:
                raise RuntimeError(f"Kelas '{C.LABEL_TARGET}' tidak ada di {C.MODEL_CARI_DIR}")
        else:
            print(f"PERINGATAN: {C.MODEL_CARI_DIR} tidak ada -> saat mencari dipakai model utama", flush=True)
    kamera = Kamera(C.CAMERA_INDEX, C.FRAME_W, C.FRAME_H, C.CAMERA_FPS, a.source)
    servo = PanTilt(dummy=a.dummy or a.source is not None)
    pelacak = PelacakTemplate()
    latar = YoloLatar(model, id_daun, model_cari if model_cari is not model else None, id_cari,
                      conf=min(C.CONF_MIN, 0.35)) if latar_aktif else None
    print(f"Model input {model.in_h}x{model.in_w}"
          + (f", model cari {model_cari.in_h}x{model_cari.in_w}" if model_cari is not model else "") + f". Servo: {servo.driver}. Rumah pan {C.PAN_RUMAH} | tilt {C.TILT_RUMAH}. "
          f"Langkah {C.LANGKAH_DERAJAT} derajat, tanpa sistem kendali. "
          + ((f"YOLO di thread terpisah ({threads} thread) + template matching tiap frame. " if latar_aktif else
              f"YOLO tiap {C.YOLO_SETIAP_N} frame + template matching. ") if C.PAKAI_TEMPLATE else "YOLO tiap frame. ")
          + "Ctrl+C untuk berhenti.", flush=True)

    def cari_dengan_yolo(frame, gray):
        nonlocal yolo_ms, cari_ms, sejak_yolo, yolo_gagal, sumber_yolo
        mencari = model_cari is not model and not pelacak.aktif and not terlihat_lalu   # belum ada daun diikuti
        m, idd = (model_cari, id_cari) if mencari else (model, id_daun)
        dets = m(frame, conf=min(C.CONF_MIN, 0.35), classes=[idd])
        if mencari:
            cari_ms = 0.7 * cari_ms + 0.3 * m.last_ms if cari_ms else m.last_ms
        else:
            yolo_ms = 0.7 * yolo_ms + 0.3 * m.last_ms if yolo_ms else m.last_ms
        sumber_yolo = "YOLO-CARI" if mencari else "YOLO"
        sejak_yolo = 0
        d = pilih_daun(dets, idd, pelacak.box)
        yolo_gagal = 0 if d is not None else yolo_gagal + 1
        if d is not None and C.PAKAI_TEMPLATE:
            pelacak.mulai(gray, d[2:])
        return d

    def posisi_dengan_latar(frame, gray):
        """Mode YOLO_LATAR: tidak pernah menunggu YOLO. Mengembalikan (daun, sumber)."""
        nonlocal yolo_gagal, yolo_ms, cari_ms
        daun, sumber = None, "TEMPLATE"
        h = latar.ambil()
        if h is not None:                                   # hasil YOLO baru (dari frame lama) datang
            yolo_ms, cari_ms = latar.ms, latar.ms_cari
            d = pilih_daun(h["dets"], h["id"], h["box_saat_kirim"])
            if d is None:
                yolo_gagal += 1
                if yolo_gagal >= 2:                         # YOLO 2x berturut-turut tidak melihat daun
                    pelacak.hentikan()
            else:
                yolo_gagal = 0
                lama = (pelacak.template, pelacak.box)
                if pelacak.mulai(h["gray"], d[2:]):         # template dari frame LAMA tempat YOLO melihat daun
                    # servo mungkin sudah bergerak sejak frame itu -> cari di frame terbaru dengan radius lebih lebar
                    box = pelacak.cari(gray, radius=2 * C.TEMPLATE_RADIUS_PX)
                    if box is not None:
                        daun, sumber = (id_daun, d[1], *box), ("YOLO-CARI" if h["mencari"] else "YOLO")
                    elif lama[0] is not None:               # gagal: lanjutkan template sebelumnya
                        pelacak.template, pelacak.box = lama
                else:
                    daun, sumber = d, ("YOLO-CARI" if h["mencari"] else "YOLO")   # daun terlalu kecil untuk template
        if daun is None and pelacak.aktif:
            box = pelacak.cari(gray)
            if box is not None:
                daun = (id_daun, pelacak.skor, *box)
        if not latar.sibuk:                                 # YOLO menganggur -> kirim frame ini
            latar.kirim(frame, gray, mencari=not pelacak.aktif, box_saat_kirim=pelacak.box)
        return daun, sumber

    logf = open(a.log, "w", newline="")
    log = csv.writer(logf)
    log.writerow(["t", "servo_pan", "servo_tilt", "ada_daun", "sumber", "conf_atau_skor", "cx", "cy", "dpan", "dtilt",
                  "fps_loop", "status"])
    t0 = time.monotonic()
    t_siap = time.monotonic() + 0.6                 # beri waktu servo sampai ke posisi rumah
    t_terakhir_lihat, sudah_rumah = time.monotonic(), True
    status_lama, fps, n, yolo_ms, sejak_yolo, yolo_gagal, t_frame_lama = None, 0.0, 0, 0.0, 0, 0, None
    cari_ms, sumber_yolo, terlihat_lalu = 0.0, "YOLO", False
    try:
        while True:
            frame = kamera.read(lebih_baru_dari=t_siap)
            if frame is None:
                if a.source:
                    break
                print("PERINGATAN: frame kamera tidak datang", flush=True)
                continue
            H, W = frame.shape[:2]
            gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY) if C.PAKAI_TEMPLATE else None

            # ---- 1. posisi daun
            daun, sumber = None, "YOLO"
            if latar_aktif:
                daun, sumber = posisi_dengan_latar(frame, gray)
            elif C.PAKAI_TEMPLATE and pelacak.aktif and sejak_yolo < C.YOLO_SETIAP_N - 1:
                box = pelacak.cari(gray)
                sejak_yolo += 1
                if box is not None:
                    daun, sumber = (id_daun, pelacak.skor, *box), "TEMPLATE"
            if daun is None and not latar_aktif:
                box_tm = pelacak.box if pelacak.aktif else None     # cadangan kalau YOLO sesekali tidak melihat
                daun = cari_dengan_yolo(frame, gray)
                sumber = sumber_yolo
                if daun is None and yolo_gagal >= 2:               # YOLO 2x berturut-turut tidak melihat daun
                    pelacak.hentikan()
                elif daun is None and box_tm is not None:
                    pelacak.box = box_tm
                    box = pelacak.cari(gray)
                    if box is not None:
                        daun, sumber = (id_daun, pelacak.skor, *box), "TEMPLATE"
            now = time.monotonic()
            terlihat_lalu = daun is not None

            dpan = dtilt = 0.0
            if daun is not None:
                t_terakhir_lihat, sudah_rumah = now, False
                dpan, dtilt, status = tentukan_langkah(daun, W, H)
                pan_lama, tilt_lama = servo.sudut
                if (dpan or dtilt) and servo.geser(dpan, dtilt):
                    t_siap = time.monotonic() + C.JEDA_SETELAH_GERAK_S
                    status = f"MENGIKUTI ({status}): pan {dpan:+.0f}, tilt {dtilt:+.0f}"
                elif dpan or dtilt:
                    status = f"DI BATAS SERVO ({status}): pan {pan_lama:.0f}, tilt {tilt_lama:.0f}"
            elif C.HILANG_KE_RUMAH_S and not sudah_rumah and now - t_terakhir_lihat > C.HILANG_KE_RUMAH_S:
                pelacak.hentikan()
                if servo.rumah():
                    t_siap = time.monotonic() + 0.6
                sudah_rumah = True
                status = "daun hilang -> kembali ke posisi rumah"
            else:
                status = "MENCARI daun (servo diam)"

            # FPS = frame yang benar-benar diproses per detik (termasuk menunggu kamera & jeda servo)
            if t_frame_lama is not None:
                f_now = 1.0 / max(now - t_frame_lama, 1e-3)
                fps = 0.8 * fps + 0.2 * f_now if fps else f_now
            t_frame_lama = now
            pan, tilt = servo.sudut
            jenis = status.split(" ")[0]
            if jenis != status_lama:                     # terminal hanya ditulis saat keadaan berubah
                print(f"[{now - t0:6.1f} s] {status}   (pan {pan:.0f}, tilt {tilt:.0f})", flush=True)
                status_lama = jenis
            if daun is not None:
                _, conf, x1, y1, x2, y2 = daun
                log.writerow([round(now - t0, 2), round(pan), round(tilt), 1, sumber, round(conf, 3),
                              round((x1 + x2) / 2), round((y1 + y2) / 2), dpan, dtilt, round(fps, 1), status])
            else:
                log.writerow([round(now - t0, 2), round(pan), round(tilt), 0, "", "", "", "", 0, 0, round(fps, 1),
                              status])
            n += 1

            info_yolo = f"YOLO {yolo_ms:.0f} ms" + (f", cari {cari_ms:.0f} ms" if model_cari is not model else "")
            if stream:
                stream.status = (f"{status} | servo pan {pan:.0f} tilt {tilt:.0f} | {fps:.1f} FPS | {info_yolo}"
                                 + (f" | {sumber}" if daun is not None else ""))
            if a.show or (stream and stream.ditonton):
                vis = gambar(frame, daun, C.LABEL_TARGET, pan, tilt, status, fps, sumber, info_yolo)
                if stream:
                    stream.update(vis)
                if a.show:
                    cv2.imshow("tracking daun", vis)
                    if cv2.waitKey(1) & 0xFF == ord("q"):
                        break
    except KeyboardInterrupt:
        pass
    finally:
        if latar:
            latar.close()
        servo.close()
        kamera.close()
        logf.close()
        if stream:
            stream.close()
        if a.show:
            cv2.destroyAllWindows()
        print(f"Selesai: {n} frame, log di {a.log}", flush=True)


if __name__ == "__main__":
    try:
        main()
    except RuntimeError as e:
        raise SystemExit(f"\nERROR: {e}")
