"""Stały podgląd kamery na żywo + automatyczne wykrywanie ognia (PBL3).

Działa na serwerze (VM). Czyta obraz z ESP32-CAM (przykład CameraWebServer, strumień :81/stream)
albo z kamery USB, cały czas pokazuje go w przeglądarce, a na tym samym obrazie wykrywa ogień.
Przy wykryciu wysyła sygnał "kamera_ogien" i zdjęcie do serwer.py (alarm wystawia serwer z fuzji).

Instalacja (Ubuntu):  sudo apt install -y python3-opencv
Uruchomienie:         python3 kamera_ai.py http://<IP_ESP32CAM>:81/stream
                      python3 kamera_ai.py 0            (kamera USB)
                      python3 kamera_ai.py film.mp4     (test na nagraniu)
Podgląd:              http://<IP_serwera>:8081          (też przez Tailscale)

Zmienne środowiskowe (opcjonalnie): PBL3_SERWER (domyślnie http://localhost:5000),
PBL3_KLUCZ, PBL3_KAMERA_ID (kamera1), PBL3_PORT_PODGLADU (8081), PBL3_POMIESZCZENIE (salon).
mTLS (Pi Maćka -> Pi Alicji): PBL3_SERWER=https://<IP_Pi_Alicji>:5443 PBL3_TLS_NAZWA=alicja
PBL3_TLS_CERT=../tls/certy/pi-macka.crt PBL3_TLS_KLUCZ=../tls/certy/pi-macka.key PBL3_TLS_CA=../tls/certy/ca.crt
Na Pi 4: sudo apt install -y python3-opencv, potem jak wyżej (adres ESP32-CAM z jej monitora portu).

Wykrywanie: kolor płomienia w przestrzeni HSV (jasne, nasycone, czerwono-żółte piksele)
+ migotanie (płomień zmienia kształt z klatki na klatkę, lampa czy pomarańczowa koszulka nie).
To prosty, wyjaśnialny punkt startowy; w kolejnym kroku można podmienić funkcję ocen_klatke()
na wytrenowany model (np. YOLO wytrenowany na zbiorze zdjęć pożarów).
"""
import json
import os
import sys
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import cv2
import numpy as np

ZRODLO = sys.argv[1] if len(sys.argv) > 1 else "0"
SERWER = os.environ.get("PBL3_SERWER", "http://localhost:5000")
KLUCZ = os.environ.get("PBL3_KLUCZ", "")
ID_KAMERY = os.environ.get("PBL3_KAMERA_ID", "kamera1")
PORT = int(os.environ.get("PBL3_PORT_PODGLADU", 8081))
POMIESZCZENIE = os.environ.get("PBL3_POMIESZCZENIE", "salon")  # to samo co w konfiguracji węzła Pi 4
TLS = None
if SERWER.startswith("https://"):
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
    import tls_pbl3
    TLS = tls_pbl3.kontekst_klienta(os.environ["PBL3_TLS_CERT"], os.environ["PBL3_TLS_KLUCZ"],
                                    os.environ["PBL3_TLS_CA"])

PROG_WYNIKU = 0.5         # od jakiego wyniku klatka jest "podejrzana"
KLATEK_DO_ALARMU = 8      # ile podejrzanych klatek z rzędu = alarm (ok. 1 s przy 8 fps)
PRZERWA_ALARMOW_S = 10    # co ile s powtarzać sygnał, dopóki widać ogień (serwer pamięta go 30 s)

stan = {"wynik": 0.0, "alarm": False, "ostatni_alarm": None, "fps": 0.0, "polaczono": False}
klatka_jpeg = None
blokada = threading.Lock()
nowa_klatka = threading.Condition(blokada)


def ocen_klatke(klatka, poprzednia_maska):
    """Zwraca (wynik 0..1, maska ognia, prostokąty podejrzanych obszarów)."""
    male = cv2.resize(klatka, (320, 240))
    hsv = cv2.cvtColor(male, cv2.COLOR_BGR2HSV)
    # odcienie czerwień-pomarańcz-żółć, mocno nasycone i jasne
    maska = cv2.inRange(hsv, (0, 100, 180), (35, 255, 255))
    maska = cv2.morphologyEx(maska, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    udzial = cv2.countNonZero(maska) / maska.size

    migotanie = 0.0
    if poprzednia_maska is not None and cv2.countNonZero(maska):
        zmiana = cv2.countNonZero(cv2.bitwise_xor(maska, poprzednia_maska))
        migotanie = min(zmiana / max(cv2.countNonZero(maska), 1), 1.0)

    # duży, jasny i migoczący obszar -> wysoki wynik
    wynik = min(udzial / 0.02, 1.0) * (0.4 + 0.6 * min(migotanie / 0.3, 1.0))

    skala_x, skala_y = klatka.shape[1] / 320, klatka.shape[0] / 240
    kontury, _ = cv2.findContours(maska, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    prostokaty = []
    for k in kontury:
        if cv2.contourArea(k) > 30:
            x, y, w, h = cv2.boundingRect(k)
            prostokaty.append((int(x * skala_x), int(y * skala_y), int(w * skala_x), int(h * skala_y)))
    return wynik, maska, prostokaty


def wyslij_alarm(wynik, jpeg, seq):
    naglowki = {"X-Klucz": KLUCZ} if KLUCZ else {}
    # kamera nie wystawia alarmu sama: wysyła sygnał "kamera_ogien", a alarm wystawia serwer
    # z fuzji z czujnikami w tym samym pomieszczeniu (dym, płomień, temperatura)
    pomiar = {"id": ID_KAMERY, "seq": seq, "kamera_ogien": 1, "zrodlo": "kamera_ai",
              "pewnosc": round(wynik, 2), "pomieszczenie": POMIESZCZENIE}
    try:
        for sciezka, tresc, typ in (("/dane", json.dumps(pomiar).encode(), {"Content-Type": "application/json"}),
                                    ("/zdjecie", jpeg, {"Content-Type": "image/jpeg", "X-Id": ID_KAMERY})):
            if TLS:
                tls_pbl3.wyslij(SERWER + sciezka, tresc, {**typ, **naglowki}, TLS, os.environ.get("PBL3_TLS_NAZWA"))
            else:
                urllib.request.urlopen(urllib.request.Request(SERWER + sciezka, tresc, {**typ, **naglowki}), timeout=5)
        print(f"sygnał ognia z kamery wysłany (pewność {wynik:.2f})")
    except OSError as e:
        print("Nie udało się wysłać alarmu:", e)


def petla_kamery():
    global klatka_jpeg
    zrodlo = int(ZRODLO) if ZRODLO.isdigit() else ZRODLO
    poprzednia_maska, podejrzane, seq = None, 0, 0
    ostatni_alarm_t = 0.0
    while True:
        kamera = cv2.VideoCapture(zrodlo)
        if not kamera.isOpened():
            stan["polaczono"] = False
            print(f"Brak obrazu z {ZRODLO}, ponawiam za 3 s...")
            time.sleep(3)
            continue
        stan["polaczono"] = True
        print("Połączono z kamerą:", ZRODLO)
        t_poprz = time.time()
        while True:
            ok, klatka = kamera.read()
            if not ok:
                if isinstance(zrodlo, str) and os.path.isfile(zrodlo):
                    kamera.set(cv2.CAP_PROP_POS_FRAMES, 0)  # nagranie testowe: od początku
                    continue
                print("Utracono obraz, łączę ponownie...")
                break

            wynik, poprzednia_maska, prostokaty = ocen_klatke(klatka, poprzednia_maska)
            podejrzane = podejrzane + 1 if wynik >= PROG_WYNIKU else 0
            alarm = podejrzane >= KLATEK_DO_ALARMU

            kolor = (0, 0, 255) if alarm else (0, 200, 255)
            if wynik >= PROG_WYNIKU:
                for x, y, w, h in prostokaty:
                    cv2.rectangle(klatka, (x, y), (x + w, y + h), kolor, 2)
            napis = f"{time.strftime('%H:%M:%S')}  ogien: {wynik:.2f}" + ("  ALARM!" if alarm else "")
            cv2.putText(klatka, napis, (8, 22), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 0, 0), 3)
            cv2.putText(klatka, napis, (8, 22), cv2.FONT_HERSHEY_SIMPLEX, 0.6, kolor if wynik >= PROG_WYNIKU else (255, 255, 255), 1)
            jpeg = cv2.imencode(".jpg", klatka, [cv2.IMWRITE_JPEG_QUALITY, 75])[1].tobytes()

            teraz = time.time()
            stan.update(wynik=round(wynik, 2), alarm=alarm,
                        fps=round(0.9 * stan["fps"] + 0.1 / max(teraz - t_poprz, 1e-3), 1))
            t_poprz = teraz
            with nowa_klatka:
                klatka_jpeg = jpeg
                nowa_klatka.notify_all()

            if alarm and teraz - ostatni_alarm_t > PRZERWA_ALARMOW_S:
                ostatni_alarm_t = teraz
                seq += 1
                stan["ostatni_alarm"] = time.strftime("%H:%M:%S")
                threading.Thread(target=wyslij_alarm, args=(wynik, jpeg, seq), daemon=True).start()
            if isinstance(zrodlo, str) and os.path.isfile(zrodlo):
                time.sleep(1 / 15)  # nagranie: tempo jak na żywo
        kamera.release()


STRONA = """<!doctype html><meta charset="utf-8"><title>PBL3 kamera na żywo</title>
<style>body{font-family:sans-serif;margin:20px;background:#111;color:#eee}
img{max-width:100%;border:3px solid #444}#s.alarm{color:#f44;font-weight:bold}</style>
<h2>Kamera na żywo: ID</h2><img src="/stream"><p id="s">...</p>
<script>
setInterval(async () => {
  const s = await (await fetch('/stan')).json();
  const el = document.getElementById('s');
  el.className = s.alarm ? 'alarm' : '';
  el.textContent = (s.polaczono ? 'połączono' : 'brak obrazu') + ' | wynik ognia: ' + s.wynik +
    ' | ' + s.fps + ' fps' + (s.ostatni_alarm ? ' | ostatni alarm: ' + s.ostatni_alarm : '') +
    (s.alarm ? ' | ALARM!' : '');
}, 500);
</script>"""


class Podglad(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/stream":
            self.send_response(200)
            self.send_header("Content-Type", "multipart/x-mixed-replace; boundary=klatka")
            self.end_headers()
            try:
                while True:
                    with nowa_klatka:
                        nowa_klatka.wait(timeout=5)
                        jpeg = klatka_jpeg
                    if jpeg:
                        self.wfile.write(b"--klatka\r\nContent-Type: image/jpeg\r\nContent-Length: "
                                         + str(len(jpeg)).encode() + b"\r\n\r\n" + jpeg + b"\r\n")
            except (BrokenPipeError, ConnectionResetError):
                return  # widz zamknął kartę
        tresc, typ = ((json.dumps(stan).encode(), "application/json") if self.path == "/stan"
                      else (STRONA.replace("ID", ID_KAMERY).encode(), "text/html; charset=utf-8"))
        self.send_response(200)
        self.send_header("Content-Type", typ)
        self.end_headers()
        self.wfile.write(tresc)

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    threading.Thread(target=petla_kamery, daemon=True).start()
    print(f"Podgląd na żywo: http://<IP_tego_komputera>:{PORT}  (alarmy -> {SERWER})")
    ThreadingHTTPServer(("0.0.0.0", PORT), Podglad).serve_forever()
