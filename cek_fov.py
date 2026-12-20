"""
CEK LUAS PANDANG WEBCAM di beberapa resolusi (apakah ada resolusi yang memotong / "zoom in").

  python cek_fov.py            # simpan foto tiap resolusi + fov_banding.jpg (semua foto berdampingan)
  python -m http.server 8000   # lalu buka http://<ip-pi>:8000/fov_banding.jpg di browser laptop/HP

Arahkan kamera ke benda yang tidak bergerak (mis. dinding dengan beberapa benda) selama program jalan.
Bandingkan: kalau di satu resolusi benda di tepi gambar HILANG (gambar lebih "dekat"), resolusi itu memotong sensor.
Pilih resolusi 4:3 dengan pandangan PALING LEBAR, lalu isi FRAME_W, FRAME_H di config.py.
Juga mencetak pengaturan zoom webcam (kalau ada).
"""
import subprocess

import cv2
import numpy as np

import config as C

RESOLUSI = [(320, 240), (640, 480), (800, 600), (1280, 720), (1280, 960)]


def pengaturan_kamera(dev):
    try:
        out = subprocess.run(["v4l2-ctl", "-d", dev, "--list-ctrls"], capture_output=True, text=True, timeout=5).stdout
    except (FileNotFoundError, subprocess.TimeoutExpired):
        return "  (v4l2-ctl tidak ada: sudo apt install v4l-utils)"
    zoom = [b.strip() for b in out.splitlines() if "zoom" in b.lower()]
    return "\n".join("  " + z for z in zoom) if zoom else "  tidak ada pengaturan zoom (zoom optik/digital tidak didukung)"


def main():
    dev = f"/dev/video{C.CAMERA_INDEX}"
    print(f"Webcam {dev}. Pengaturan zoom:\n{pengaturan_kamera(dev)}\n")
    gambar = []
    for w, h in RESOLUSI:
        cap = cv2.VideoCapture(C.CAMERA_INDEX, cv2.CAP_V4L2)
        cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"MJPG"))
        cap.set(cv2.CAP_PROP_FRAME_WIDTH, w)
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, h)
        f = None
        for _ in range(15):                        # beberapa frame pertama: eksposur belum stabil
            ok, x = cap.read()
            if ok:
                f = x
        cap.release()
        if f is None:
            print(f"{w}x{h}: gagal mengambil gambar")
            continue
        aw, ah = f.shape[1], f.shape[0]
        nama = f"fov_{aw}x{ah}.jpg"
        cv2.imwrite(nama, f)
        print(f"diminta {w}x{h} -> webcam memberi {aw}x{ah} (rasio {aw / ah:.2f})  -> {nama}")
        kecil = cv2.resize(f, (480, round(480 * ah / aw)))
        cv2.rectangle(kecil, (0, 0), (480, 28), (0, 0, 0), -1)
        cv2.putText(kecil, f"{aw}x{ah}", (8, 20), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 255, 255), 1, cv2.LINE_AA)
        gambar.append(kecil)
    if gambar:
        tinggi = max(g.shape[0] for g in gambar)
        baris = [cv2.copyMakeBorder(g, 0, tinggi - g.shape[0], 0, 6, cv2.BORDER_CONSTANT, value=(40, 40, 40))
                 for g in gambar]
        cv2.imwrite("fov_banding.jpg", np.hstack(baris))
        print("\nSemua foto berdampingan: fov_banding.jpg")


if __name__ == "__main__":
    main()
