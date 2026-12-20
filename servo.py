"""
Dua servo kamera (pan = bawah, tilt = atas) di PWM HARDWARE Raspberry Pi (/sys/class/pwm).
Pulsa dibuat chip PWM, bukan CPU -> servo tidak gemetar walau YOLO memakai CPU 100 %.

  PanTilt(dummy=False)   .geser(dpan, dtilt)   .ke(pan, tilt)   .rumah()   .close()
Semua sudut dalam sudut SERVO 0..180 dan selalu dibatasi ke PAN_BATAS / TILT_BATAS di config.py.
"""
import glob
import os
import time

import config as C

PWM_ROOT = "/sys/class/pwm"
KANAL_PWM = {12: 0, 18: 0, 13: 1, 19: 1}     # GPIO -> kanal PWM hardware Pi 3


def _tulis(path, nilai):
    with open(path, "w") as f:
        f.write(str(int(nilai)))


def _cari_pwmchip():
    for p in sorted(glob.glob(f"{PWM_ROOT}/pwmchip*")):
        try:
            if int(open(f"{p}/npwm").read()) >= 2:
                return p
        except (OSError, ValueError):
            pass
    raise RuntimeError("PWM hardware belum aktif (tidak ada /sys/class/pwm/pwmchip* dengan 2 kanal).\n"
                       "  Jalankan sekali:  bash aktifkan_pwm_hw.sh   lalu   sudo reboot")


class HwPwmServo:
    """Satu servo: sudut 0..180 -> pulsa SERVO_MIN_PULSE..SERVO_MAX_PULSE, 50 Hz."""

    def __init__(self, gpio, sudut_awal):
        if gpio not in KANAL_PWM:
            raise RuntimeError(f"GPIO {gpio} tidak bisa PWM hardware. Pakai GPIO 12 dan 13 (pin fisik 32 dan 33).")
        chip = _cari_pwmchip()
        self.dir = f"{chip}/pwm{KANAL_PWM[gpio]}"
        if not os.path.isdir(self.dir):
            _tulis(f"{chip}/export", KANAL_PWM[gpio])
        t0 = time.monotonic()
        while True:                               # udev butuh sesaat memberi hak akses setelah export
            try:
                with open(f"{self.dir}/period", "w"):
                    break
            except (PermissionError, FileNotFoundError) as e:
                if time.monotonic() - t0 > 3:
                    raise RuntimeError(f"Tidak bisa menulis {self.dir}/period. Jalankan bash aktifkan_pwm_hw.sh, "
                                       "reboot, lalu coba lagi.") from e
                time.sleep(0.05)
        self.period = 20_000_000                  # 50 Hz dalam nanodetik
        try:
            _tulis(f"{self.dir}/enable", 0)
        except OSError:
            pass
        _tulis(f"{self.dir}/duty_cycle", 0)
        _tulis(f"{self.dir}/period", self.period)
        self.sudut, self.aktif = None, False
        self.atur(sudut_awal)

    def atur(self, a):
        a = max(0.0, min(180.0, float(a)))
        self.sudut = a
        ns = (C.SERVO_MIN_PULSE + (C.SERVO_MAX_PULSE - C.SERVO_MIN_PULSE) * a / 180.0) * 1e9
        _tulis(f"{self.dir}/duty_cycle", max(0, min(self.period, ns)))
        if not self.aktif:                         # pulsa menyala lagi setelah lepas()
            _tulis(f"{self.dir}/enable", 1)
            self.aktif = True

    def lepas(self):
        try:
            _tulis(f"{self.dir}/enable", 0)
        except OSError:
            pass
        self.aktif = False


class ServoDummy:
    def __init__(self, gpio, sudut_awal):
        self.sudut, self.aktif = float(sudut_awal), True

    def atur(self, a):
        self.sudut, self.aktif = max(0.0, min(180.0, float(a))), True

    def lepas(self):
        self.aktif = False


def _batasi(v, batas):
    return max(min(batas), min(max(batas), v))


class PanTilt:
    def __init__(self, dummy=False):
        jenis = ServoDummy if dummy else HwPwmServo
        self.pan = jenis(C.SERVO_PAN_PIN, _batasi(C.PAN_RUMAH, C.PAN_BATAS))
        self.tilt = jenis(C.SERVO_TILT_PIN, _batasi(C.TILT_RUMAH, C.TILT_BATAS))
        self.driver = "dummy (tidak bergerak)" if dummy else "PWM hardware"

    @property
    def sudut(self):
        return self.pan.sudut, self.tilt.sudut

    def ke(self, pan, tilt):
        """Pindah ke sudut servo (dibatasi). True kalau ada servo yang benar-benar berubah."""
        lama = self.sudut
        self.pan.atur(_batasi(pan, C.PAN_BATAS))
        self.tilt.atur(_batasi(tilt, C.TILT_BATAS))
        return self.sudut != lama

    def geser(self, dpan, dtilt):
        return self.ke(self.pan.sudut + dpan, self.tilt.sudut + dtilt)

    def rumah(self):
        return self.ke(C.PAN_RUMAH, C.TILT_RUMAH)

    def close(self):
        """Kembali ke posisi default (rumah), tunggu servo sampai, lalu pan dilepas."""
        self.rumah()
        time.sleep(1.0)
        self.pan.lepas()                          # pan tidak menahan beban -> dilepas
        # tilt menahan berat kamera: pulsa PWM hardware tetap menyala supaya kamera tidak melorot
