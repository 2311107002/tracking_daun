"""
Bawa kedua servo kamera ke POSISI DEFAULT (= posisi rumah di config.py: PAN_RUMAH, TILT_RUMAH; mis. pan 115, tilt 180).

  python3 servo_default.py              # sekali jalan: ke posisi default, pan dilepas, tilt tetap menahan kamera
  python3 servo_default.py --lepas      # ke posisi default, lalu KEDUA servo dilepas (dipakai saat Pi dimatikan)

Dijalankan OTOMATIS setiap Raspberry Pi menyala dan sesaat sebelum Pi mati, kalau sudah dipasang dengan:
  bash pasang_servo_default.sh
Hanya memakai config.py dan servo.py (tanpa kamera / YOLO / numpy), jadi cepat dan bisa jalan dengan python3 sistem.
Motor DC tidak disentuh.
"""
import sys
import time

import config as C
from servo import HwPwmServo


def main():
    lepas_semua = "--lepas" in sys.argv
    pan_d, tilt_d = float(C.PAN_RUMAH), float(C.TILT_RUMAH)
    # posisi servo sebelumnya tidak diketahui -> sudut default langsung dikirim, lalu tunggu servo sampai
    pan = HwPwmServo(C.SERVO_PAN_PIN, pan_d)
    tilt = HwPwmServo(C.SERVO_TILT_PIN, tilt_d)
    print(f"servo default: pan {pan_d:.0f} (GPIO {C.SERVO_PAN_PIN}) | tilt {tilt_d:.0f} (GPIO {C.SERVO_TILT_PIN})",
          flush=True)
    time.sleep(1.2)
    pan.lepas()                                   # pan tidak menahan beban -> dilepas (tidak gemetar)
    if lepas_semua:
        tilt.lepas()
        print("pan dan tilt dilepas", flush=True)
    else:
        # PWM hardware: pulsa tetap menyala setelah program selesai -> tilt menahan kamera di posisi default
        print("pan dilepas, tilt tetap menahan kamera", flush=True)


if __name__ == "__main__":
    try:
        main()
    except RuntimeError as e:
        raise SystemExit(f"ERROR: {e}")
