# Test: czujnik Arduino -> serwer (krok po kroku)

## 1. Serwer: najpierw test lokalnie na Pi (docelowo serwer stoi w domu, patrz sekcja 5)
1. Skopiuj folder na Pi, np. z laptopa: `scp -r test_serwer_czujnik pi@<IP_Pi>:~/`
2. Na Pi: `cd ~/test_serwer_czujnik && python3 serwer.py`
   Nic nie trzeba instalować, Raspberry Pi OS ma Pythona 3.
3. IP Pi sprawdzisz komendą `hostname -I`. Podgląd z laptopa/telefonu w tej samej sieci: `http://<IP_Pi>:5000`. Każdy pomiar trafia też do `pomiary.csv`.
4. Opcjonalnie autostart po włączeniu Pi: plik `pbl3-serwer.service` (instrukcja w środku).

Serwer działa też na laptopie (`python serwer.py`), gdyby Pi akurat nie było pod ręką.

## 2. Sprawdź serwer bez Arduino
Na laptopie: `python symulator.py <IP_Pi>` (albo `python symulator.py <IP_Pi> 3` dla 3 czujników), ewentualnie na samym Pi w drugim terminalu: `python3 symulator.py`. W tabeli powinny pojawiać się wiersze `sym1`, `sym2`...

## 3. Czujnik odległości HC-SR04 (Twój zestaw: Raspberry Pi 4)

**Wariant A: HC-SR04 na Arduino Uno/Nano, Arduino kablem USB do Pi** – folder `czujnik_odleglosci_uno`
1. Podłącz: VCC->5V, GND->GND, Trig->pin 9, Echo->pin 10. Wgraj `czujnik_odleglosci_uno.ino`.
2. W Monitorze portu (115200) powinny lecieć linie `{"id":"odleglosc1","seq":1,"odleglosc_cm":23.4}`. Zamknij Monitor.
3. Podłącz Arduino do Pi. Na Pi: `sudo apt install python3-serial`, potem w jednym terminalu `python3 serwer.py`, w drugim `python3 mostek_serial.py /dev/ttyACM0`.
4. Otwórz `http://<IP_Pi>:5000` i zbliżaj rękę do czujnika, wartości powinny się zmieniać.

**Wariant B: HC-SR04 prosto na GPIO Pi (bez Arduino)** – folder `czujnik_odleglosci_pi`
1. Podłączenie jest w nagłówku `odleglosc_pi.py`. **Echo koniecznie przez dzielnik 1 kΩ / 2 kΩ**, bo 5 V może uszkodzić Pi.
2. `python3 serwer.py` w jednym terminalu, `python3 odleglosc_pi.py` w drugim.

Wariant A lepiej pasuje do projektu (węzeł czujnika + węzeł agregujący na Pi), B jest najszybszy do sprawdzenia samego czujnika.

## 4a. Inne płytki: ESP32 / ESP8266 (WiFi) – folder `czujnik_esp32`
1. Arduino IDE: dodaj płytkę (Menedżer płytek: "esp32" od Espressif albo "esp8266").
2. W szkicu wpisz `WIFI_SSID`, `WIFI_HASLO` i `SERWER` = IP Raspberry Pi (`hostname -I`), port 5000.
3. Pi i ESP muszą być w tej samej sieci WiFi (najprościej hotspot z telefonu, sieć uczelniana często blokuje ruch między urządzeniami).
4. Wgraj, otwórz Monitor portu (115200). Powinno być `kod 200`, a na stronie wiersz `czujnik1`.
5. Czujnik na start: potencjometr na pin 34 (ESP32) / A0 (ESP8266). Bez niczego też wyśle "szum" z ADC, więc samą łączność da się sprawdzić od razu.

## 4b. Inne: Arduino Uno/Nano z odczytem analogowym (bez WiFi) – folder `czujnik_uno_serial`
1. Wgraj `czujnik_uno_serial.ino`, czujnik/potencjometr na A0.
2. Podłącz Uno kablem USB do Raspberry Pi. Na Pi: `sudo apt install python3-serial`.
3. `python3 mostek_serial.py /dev/ttyACM0` (czasem `/dev/ttyUSB0`, sprawdź `ls /dev/tty*`). Mostek i serwer działają wtedy na tym samym Pi.

## 4c. Kamera ESP32-CAM – folder `kamera_esp32cam`
1. Wgrywanie: nakładka ESP32-CAM-MB (USB) albo konwerter USB-TTL (5V, GND, TX→U0R, RX→U0T, GPIO0 zwarte z GND na czas wgrywania, potem rozewrzyj i RESET).
2. Arduino IDE: płytka „AI Thinker ESP32-CAM”. W szkicu wpisz WiFi, adres serwera z końcówką `/zdjecie` i `ID_KAMERY`.
3. Monitor portu (115200): `Zdjęcie ... B -> kod 200`. Na stronie serwera pojawia się sekcja „Kamery” z ostatnim zdjęciem, a wszystkie zdjęcia zapisują się w folderze `zdjecia/`.
4. Zasilanie: ESP32-CAM potrzebuje stabilnego 5 V (ok. 300 mA i więcej przy WiFi). Restartuje się w kółko? Zwykle to za słaby zasilacz albo kabel.

## 4d. Ręczny przycisk alarmu: Wemos D1 mini + 1-Button Shield – folder `przycisk_wemos`
1. Wepnij shield na D1 mini (przycisk jest na D3). Arduino IDE: pakiet „esp8266”, płytka „LOLIN(WEMOS) D1 R2 & mini”.
2. Wpisz w szkicu WiFi i adres serwera (`/dane`), wgraj, Monitor portu 115200.
3. Po starcie: `start ... kod 200`, potem co 30 s `heartbeat`. Naciśnięcie przycisku: `alarm ... kod 200`, na stronie serwera czerwony wiersz, w terminalu serwera `!!! ALARM !!!`.
4. Nie trzymaj przycisku przy włączaniu zasilania (D3 = GPIO0, wejdzie w tryb wgrywania).

## 5. Docelowo: Pi na dowolnym WiFi wysyła na serwer w domu

Układ: **Raspberry Pi + czujnik** (węzeł, w dowolnym miejscu i sieci) → internet → **serwer w domu** (`serwer.py` na komputerze albo drugim Pi, który stoi w domu).
Na Pi działa `pi_wysylacz/wysylacz.py`: czyta czujnik, nadaje numer `seq` i czas pomiaru, wysyła na serwer z kluczem. Gdy nie ma internetu, pomiary zbierają się w `bufor.jsonl` i są dosyłane po powrocie sieci, a luki w `seq` na serwerze pokazują, czy coś zginęło.

### 5.1 Jak Pi ma „zobaczyć” serwer w domu
Pi na obcym WiFi (uczelnia, hotspot) nie zna adresu Twojego komputera w domu, bo jest on za routerem (NAT). Dwie drogi:

**A. Tailscale (polecam).** Darmowy VPN, bez grzebania w routerze, działa z każdej sieci, nawet z hotspotu w telefonie. Do tego VPN jest wprost w wymaganiach projektu (Etap 1/2: DNS/Proxy/VPN), więc od razu jest o czym napisać w raporcie.
1. Na serwerze w domu i na Pi zainstaluj Tailscale (Pi: `curl -fsSL https://tailscale.com/install.sh | sh`, potem `sudo tailscale up`; Windows/Linux: instalator z tailscale.com) i zaloguj oba na to samo konto.
2. Na serwerze sprawdź adres: `tailscale ip -4` (np. `100.101.102.103`).
3. W `pi_wysylacz/konfiguracja.json` wpisz `"serwer": "http://100.101.102.103:5000/dane"`.
4. Na Windowsie zezwól Pythonowi w zaporze (lub otwórz port 5000).

**B. Przekierowanie portu na routerze + DDNS.** Na routerze w domu przekieruj port (np. 5000) na komputer z serwerem, załóż darmową nazwę w DuckDNS (`mojdom.duckdns.org`), bo domowe IP się zmienia. W konfiguracji: `"serwer": "http://mojdom.duckdns.org:5000/dane"`. Minusy: serwer jest widoczny dla całego internetu (koniecznie z kluczem), ruch idzie otwartym HTTP, a niektórzy operatorzy (CGNAT, internet mobilny) w ogóle na to nie pozwalają.

### 5.2 Klucz
Na serwerze uruchamiaj z kluczem: `PBL3_KLUCZ=tajne123 python3 serwer.py` (Windows PowerShell: `$env:PBL3_KLUCZ="tajne123"; python serwer.py`). Ten sam klucz wpisz w `konfiguracja.json`. Zapytania bez klucza dostaną błąd 401.

### 5.3 Zmienne WiFi na Pi
Raspberry Pi OS (Bookworm) zapamiętuje każdą sieć i sam łączy się z tą, która jest w zasięgu:
```
sudo nmcli dev wifi connect "Dom_WiFi" password "haslo1"
sudo nmcli dev wifi connect "Hotspot_Telefon" password "haslo2"
nmcli connection show                                 # lista zapamiętanych sieci
sudo nmcli connection modify "Hotspot_Telefon" connection.autoconnect-priority 10   # preferowana
```
Pierwszą sieć najprościej ustawić już przy nagrywaniu karty w Raspberry Pi Imager (ustawienia: WiFi, SSH). Hotspot z telefonu to najpewniejszy sposób na demo, bo sieci uczelniane (eduroam) wymagają logowania kontem i często blokują nietypowy ruch.

### 5.4 Uruchomienie na Pi
1. Ustaw `"czujnik"` w `konfiguracja.json`: `"symulacja"` (najpierw, do testu samej łączności), potem `"gpio"` albo `"serial"`.
2. Test ręczny: `python3 wysylacz.py`. Powinno być `wysłano {...}`, a na serwerze w domu nowe wiersze w tabeli.
3. Autostart: `pbl3-wysylacz.service` (instrukcja w pliku). Wtedy wystarczy włączyć Pi w dowolnym miejscu ze znanym WiFi i dane same zaczną spływać.
4. Test odporności: wyłącz hotspot na minutę i włącz z powrotem. Na Pi pojawi się „serwer niedostępny”, potem „dosłano N zaległych”, a na serwerze nie będzie luk w `seq`.

## 6. Kamera na żywo + wykrywanie ognia – folder `kamera_ai`
Układ: ESP32-CAM (strumień wideo) → `kamera_ai.py` na serwerze (VM) → podgląd w przeglądarce dla dowolnej liczby osób + alarm i zdjęcie do `serwer.py`.
ESP32-CAM obsługuje naraz tylko jednego widza, dlatego obraz bierze serwer i to on go rozsyła dalej.

1. ESP32-CAM: wgraj przykład Arduino IDE → Przykłady → ESP32 → Camera → **CameraWebServer** (model `CAMERA_MODEL_AI_THINKER`, wpisz WiFi). W Monitorze portu zobaczysz jego IP. Strumień: `http://<IP_ESP>:81/stream`.
2. Na serwerze (VM): `sudo apt install -y python3-opencv`, potem w osobnym terminalu obok serwer.py:
   `python3 kamera_ai.py http://<IP_ESP>:81/stream`
   Zamiast ESP32-CAM może być kamera USB: `python3 kamera_ai.py 0`.
3. Podgląd na żywo: `http://<IP_serwera>:8081` (przez Tailscale: `http://100.x.y.z:8081` z dowolnego miejsca). Na obrazie: czas, wynik „ogień 0–1”, czerwone ramki wokół podejrzanych obszarów.
4. Gdy przez ok. 1 s obraz wygląda jak ogień, idzie alarm (`typ: alarm, zrodlo: kamera_ai`) i zdjęcie do serwer.py (czerwony wiersz + zdjęcie w sekcji „Kamery”). Kolejny alarm najwcześniej po 30 s.
5. Test bez kamery: `python3 zrob_film_testowy.py && python3 kamera_ai.py film_testowy.mp4`.

Wykrywanie to na razie kolor płomienia + migotanie (bez trenowania). Fałszywe alarmy może dawać np. migający pomarańczowy ekran; kolejnym krokiem jest model uczony na zdjęciach pożarów (np. YOLO) w miejscu funkcji `ocen_klatke()`.

## Najczęstsze problemy
- `kod -1` na ESP: zły IP serwera albo serwer na Pi nie jest uruchomiony. Sprawdź z laptopa, czy `http://<IP_Pi>:5000` się otwiera.
- ESP nie łączy się z WiFi: ESP działa tylko na 2,4 GHz.
- Kolumna "Utracone pakiety" liczy luki w numerach `seq` – to już zalążek trybu testowego pod Etap 3.

- `401` w wysyłaczu: inny klucz w `konfiguracja.json` niż `PBL3_KLUCZ` na serwerze.
- `timed out` przez Tailscale: sprawdź `tailscale status` na obu urządzeniach i zaporę na serwerze.

## Dalej
Następny krok: prawdziwy czujnik (np. DHT22/BME280 + MQ-2), potem zamiana HTTP na MQTT (Mosquitto) i dodanie CRC, zgodnie z `plan_etapu_2.md`.
