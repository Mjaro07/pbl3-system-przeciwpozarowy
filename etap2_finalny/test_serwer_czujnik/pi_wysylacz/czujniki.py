"""Czujniki węzłów PBL3 (lekkie: tylko gpiozero, pyserial i smbus2 z apt, bez pip)."""
import math
import os
import random
import struct
import threading
import time


class PMS7003:
    """Czujnik pyłu Plantower PMS7003 na UART (9600 8N1, tryb aktywny: ramka co ok. 1 s)."""

    def __init__(self, port="/dev/serial0"):
        import serial
        self.uart = serial.Serial(port, 9600, timeout=2)
        self.ostatni = {}
        self.czas = 0.0
        self.bledy = 0
        threading.Thread(target=self._czytaj, daemon=True).start()

    def _czytaj(self):
        while True:
            if self.uart.read(1) != b"\x42" or self.uart.read(1) != b"\x4d":
                continue
            reszta = self.uart.read(30)
            ramka = b"\x42\x4d" + reszta
            if len(ramka) != 32 or sum(ramka[:30]) != struct.unpack(">H", ramka[30:])[0]:
                self.bledy += 1
                continue
            w = struct.unpack(">13H", ramka[4:30])
            self.ostatni = {"pm1": w[3], "pm25": w[4], "pm10": w[5]}
            self.czas = time.time()

    def odczyt(self):
        if time.time() - self.czas > 10:
            return {"pm_blad": "brak ramek z PMS7003"}
        return dict(self.ostatni)


class _WejscieZatrzask:
    """Wejście cyfrowe, które pamięta krótkie zdarzenia między odczytami (zatrzask)."""

    def __init__(self, gpio, aktywny_niski, pull_up, pole, przy_zdarzeniu=None):
        from gpiozero import DigitalInputDevice
        if pull_up is None:
            self.we = DigitalInputDevice(gpio, pull_up=None, active_state=not aktywny_niski)
        else:
            self.we = DigitalInputDevice(gpio, pull_up=pull_up)
        self.pole = pole
        self.zatrzask = False

        def aktywne():
            self.zatrzask = True
            if przy_zdarzeniu:
                przy_zdarzeniu()
        self.we.when_activated = aktywne

    def odczyt(self):
        stan = self.we.is_active or self.zatrzask
        self.zatrzask = False
        return {self.pole: int(stan)}


class KY026(_WejscieZatrzask):
    """Czujnik płomienia KY-026, wyjście DO (próg ustawia się potencjometrem na module)."""

    def __init__(self, gpio=27, aktywny_niski=True, przy_zdarzeniu=None):
        super().__init__(gpio, aktywny_niski, None, "plomien", przy_zdarzeniu)


class PIR(_WejscieZatrzask):
    """HC-SR501: wyjście 3,3 V = ruch. Po włączeniu potrzebuje ok. 1 min na ustabilizowanie."""

    def __init__(self, gpio=23):
        super().__init__(gpio, False, False, "ruch")


class Buzzer:
    """Buzzer: sygnał przerywany = alarm."""

    def __init__(self, gpio=18, aktywny_niski=False, pasywny=False):
        self.pasywny = pasywny
        if pasywny:
            from gpiozero import PWMOutputDevice
            self.b = PWMOutputDevice(gpio, active_high=not aktywny_niski, frequency=2000)
        else:
            from gpiozero import Buzzer as _B
            self.b = _B(gpio, active_high=not aktywny_niski)
        self.wlaczony = False
        self._stop = threading.Event()

    def _pisk_pasywny(self):
        while not self._stop.is_set():
            self.b.value = 0.5
            if self._stop.wait(0.3):
                break
            self.b.value = 0
            self._stop.wait(0.2)
        self.b.value = 0

    def test(self, czas=1.0):
        """Ciągły pisk przez `czas` sekund (sprawdzenie podłączenia)."""
        if self.pasywny:
            self.b.value = 0.5
        else:
            self.b.on()
        time.sleep(czas)
        self.b.off()

    def ustaw(self, alarm):
        if alarm and not self.wlaczony:
            if self.pasywny:
                self._stop.clear()
                threading.Thread(target=self._pisk_pasywny, daemon=True).start()
            else:
                self.b.beep(on_time=0.3, off_time=0.2)
        elif not alarm and self.wlaczony:
            if self.pasywny:
                self._stop.set()
            else:
                self.b.off()
        self.wlaczony = alarm


class BME280Czujnik:
    def __init__(self, katalog_sterownika):
        import sys
        sys.path.append(katalog_sterownika)
        from bme280 import BME280
        self.c = BME280()
        print(f"BME280: {self.c.model} pod 0x{self.c.adres:02x}")

    def odczyt(self):
        return self.c.odczyt()


class CCS811:
    """CJMCU-811 = CCS811: lotne związki organiczne TVOC [ppb] i szacowane eCO2 [ppm], I2C 0x5A/0x5B."""

    def __init__(self, adres=None, magistrala=1):
        try:
            from smbus2 import SMBus
        except ImportError:
            from smbus import SMBus
        self.bus = SMBus(magistrala)
        self.adres = adres if adres is not None else self._znajdz_adres()
        if self.bus.read_byte_data(self.adres, 0x20) != 0x81:
            raise RuntimeError(f"pod 0x{self.adres:02x} nie ma CCS811")
        if not self.bus.read_byte_data(self.adres, 0x00) & 0x10:
            raise RuntimeError("CCS811 nie ma poprawnego firmware'u")
        if not self.bus.read_byte_data(self.adres, 0x00) & 0x80:
            self.bus.write_byte(self.adres, 0xF4)
            time.sleep(0.1)
        self.bus.write_byte_data(self.adres, 0x01, 0x10)
        self.ostatni = {}
        print(f"CCS811 pod 0x{self.adres:02x}")

    def _znajdz_adres(self):
        for adres in (0x5A, 0x5B):
            try:
                if self.bus.read_byte_data(adres, 0x20) == 0x81:
                    return adres
            except OSError:
                pass
        raise RuntimeError("nie widzę CCS811 pod 0x5A/0x5B: WAK do GND? I2C 10 kHz?")

    def odczyt(self):
        d = self.bus.read_i2c_block_data(self.adres, 0x02, 6)
        status = d[4]
        if status & 0x01:
            kod = self.bus.read_byte_data(self.adres, 0xE0)
            return {"ccs_blad": f"0x{kod:02x}"}
        if status & 0x08:
            self.ostatni = {"eco2_ppm": (d[0] << 8) | d[1], "tvoc_ppb": (d[2] << 8) | d[3]}
        return dict(self.ostatni)

    def kompensuj(self, pomiar):
        """Podaje CCS811 temperaturę i wilgotność z BME280 (dokładniejsze TVOC)."""
        t, h = pomiar.get("temp_c"), pomiar.get("wilgotnosc_proc")
        if t is None or h is None:
            return
        h_raw, t_raw = round(h * 512), round((t + 25) * 512)
        try:
            self.bus.write_i2c_block_data(self.adres, 0x05,
                                          [h_raw >> 8, h_raw & 0xFF, t_raw >> 8, t_raw & 0xFF])
        except OSError:
            pass


class Symulacja:
    """Udaje komplet czujników Pi Zero W (dla Pi 4, które obsługuje tylko kamerę)."""

    def __init__(self, plik_pozaru="/tmp/pbl3_pozar"):
        self.plik = plik_pozaru
        self.t0 = time.time()
        self.t_poprz = self.t0
        self.temp = 21.5 + random.uniform(-0.5, 0.5)
        self.wilg = 40.0
        self.pm25 = 8.0
        self.tvoc = 60.0
        self.pozar_od = None

    def odczyt(self):
        teraz = time.time()
        dt = min(teraz - self.t_poprz, 10)
        self.t_poprz = teraz
        pozar = os.path.exists(self.plik)
        if pozar and self.pozar_od is None:
            self.pozar_od = teraz
            print(">>> SYMULACJA: start pożaru <<<")
        if not pozar and self.pozar_od is not None:
            self.pozar_od = None
            print(">>> SYMULACJA: koniec pożaru, wartości wracają do normy <<<")

        temp_cel = 22.0 + 0.8 * math.sin((teraz - self.t0) / 600)
        pm_cel = 8 + 4 * math.sin((teraz - self.t0) / 300)
        wilg_cel = 40.0
        tvoc_cel = 60 + 30 * math.sin((teraz - self.t0) / 400)
        plomien = 0
        if self.pozar_od is not None:
            t = teraz - self.pozar_od
            temp_cel = min(22 + 0.4 * t, 80)
            pm_cel = min(8 * math.exp(t / 6), 800)
            wilg_cel = max(40 - 0.3 * t, 15)
            tvoc_cel = min(60 * math.exp(t / 5), 6000)
            plomien = int(t > 15 and random.random() > 0.1)
        k = 1 - math.exp(-dt / 30)
        self.temp += (temp_cel - self.temp) * (k if self.pozar_od is None else 1)
        self.pm25 += (pm_cel - self.pm25) * (k if self.pozar_od is None else 1)
        self.wilg += (wilg_cel - self.wilg) * k
        self.tvoc += (tvoc_cel - self.tvoc) * (k if self.pozar_od is None else 1)
        tvoc = max(0, round(self.tvoc + random.gauss(0, 5)))
        pm25 = max(0, round(self.pm25 + random.gauss(0, 1.5)))
        return {
            "temp_c": round(self.temp + random.gauss(0, 0.05), 2),
            "wilgotnosc_proc": round(self.wilg + random.gauss(0, 0.3), 1),
            "cisnienie_hpa": round(1013.2 + random.gauss(0, 0.1), 2),
            "pm1": round(pm25 * 0.7),
            "pm25": pm25,
            "pm10": round(pm25 * 1.3),
            "plomien": plomien,
            "ruch": int(random.random() < 0.05),
            "tvoc_ppb": tvoc,
            "eco2_ppm": 400 + round(tvoc * 0.9),
            "symulacja": 1,
        }
