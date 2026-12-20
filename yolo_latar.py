"""
YOLO di THREAD TERPISAH (latar belakang).

Loop utama tidak pernah menunggu YOLO: ia mengirim frame (kirim) kalau YOLO sedang menganggur, lalu tetap jalan
memakai template matching di setiap frame. Hasil YOLO diambil (ambil) begitu selesai, beberapa ratus ms kemudian.
NCNN melepas kunci Python (GIL) saat menghitung, jadi loop utama benar-benar tetap jalan selama YOLO bekerja.

Hasil YOLO menyangkut frame LAMA (saat dikirim). Karena itu yang dikembalikan juga gambar abu-abu frame lama itu:
template dibuat dari frame lama, lalu dicari di frame terbaru (lihat tracking_daun.py).
"""
import threading
import time


class YoloLatar:
    def __init__(self, model, id_daun, model_cari=None, id_cari=None, conf=0.35):
        self.model, self.id_daun = model, id_daun
        self.model_cari, self.id_cari = model_cari or model, id_cari if model_cari else id_daun
        self.conf = conf
        self._cv = threading.Condition()
        self._tugas = None            # (frame, gray, mencari, box_saat_kirim)
        self._hasil = None
        self._jalan = True
        self.sibuk = False
        self.ms = self.ms_cari = 0.0
        threading.Thread(target=self._loop, daemon=True).start()

    def kirim(self, frame, gray, mencari, box_saat_kirim=None):
        """Mulai YOLO pada frame ini kalau sedang menganggur. True kalau diterima."""
        with self._cv:
            if self.sibuk:
                return False
            self.sibuk = True
            self._tugas = (frame, gray, mencari, box_saat_kirim, time.monotonic())
            self._cv.notify()
        return True

    def ambil(self):
        """Hasil terbaru atau None: dict(dets, id, gray, mencari, box_saat_kirim, umur_s)."""
        with self._cv:
            h, self._hasil = self._hasil, None
        if h is not None:
            h["umur_s"] = time.monotonic() - h.pop("t_kirim")
        return h

    def _loop(self):
        while True:
            with self._cv:
                while self._tugas is None and self._jalan:
                    self._cv.wait()
                if not self._jalan:
                    return
                frame, gray, mencari, box, t_kirim = self._tugas
                self._tugas = None
            m, idd = (self.model_cari, self.id_cari) if mencari else (self.model, self.id_daun)
            dets = m(frame, conf=self.conf, classes=[idd])
            if mencari and m is not self.model:
                self.ms_cari = 0.7 * self.ms_cari + 0.3 * m.last_ms if self.ms_cari else m.last_ms
            else:
                self.ms = 0.7 * self.ms + 0.3 * m.last_ms if self.ms else m.last_ms
            with self._cv:
                self._hasil = {"dets": dets, "id": idd, "gray": gray, "mencari": mencari and m is not self.model,
                               "box_saat_kirim": box, "t_kirim": t_kirim}
                self.sibuk = False

    def close(self):
        with self._cv:
            self._jalan = False
            self._cv.notify()
