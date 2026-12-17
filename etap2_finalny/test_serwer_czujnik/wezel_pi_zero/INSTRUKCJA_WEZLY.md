# Węzły PBL3: Pi Zero W (prawdziwe czujniki) + Pi 4 (kamera, czujniki symulowane)

Podział:
- **Pi Zero W** = wszystkie prawdziwe czujniki: PMS7003 (pył/dym), KY-026 (płomień), PIR (ruch), BME280 (temp./wilgotność), CJMCU-811 (gazy TVOC / eCO2), buzzer, przycisk alarmu.
- **Pi 4** = tylko ESP32-CAM (podgląd na żywo + wykrywanie ognia w obrazie). Dane „czujników” Pi 4 są generowane programowo (realistyczne wartości, pożar na żądanie).
- **Serwer (VM serwer-bot)** = odbiera dane z obu węzłów w tym samym formacie i **sam wystawia alarm** z fuzji czujników (dym PM2.5 + płomień + temperatura + kamera). Odpowiedź serwera mówi węzłowi, czy jest alarm, a wtedy Pi Zero włącza buzzer.

Pliki (wszystko w `test_serwer_czujnik/`):
| Plik | Co robi |
|---|---|
| `pi_wysylacz/wysylacz.py` | program węzła (ten sam na obu Pi, inny plik konfiguracji) |
| `pi_wysylacz/czujniki.py` | obsługa PMS7003, KY-026, PIR, buzzera, BME280, CJMCU-811 i symulacji |
| `pi_wysylacz/konfiguracja_pi_zero.json` / `konfiguracja_pi4.json` | ustawienia węzłów |
| `pi_wysylacz/test_czujnikow_zero.py` | test czujników Pi Zero bez serwera |
| `pi_wysylacz/pozar.sh` | start/stop symulowanego pożaru na Pi 4 |
| `pi_wysylacz/pbl3-zero.service`, `pbl3-pi4.service` | autostart |
| `serwer.py` | serwer z fuzją czujników (port 5000) |
| `kamera_ai/kamera_ai.py` | podgląd ESP32-CAM + wykrywanie ognia (port 8081) |
| `wezel_pi_zero/schemat_pi_zero.png` | schemat podłączenia Pi Zero W |

Gotowa paczka do skopiowania na oba Pi: `pbl3_wezly.zip`.

---

## Część A. Serwer (VM serwer-bot)

1. Włącz VM, sprawdź IP (`ip a`, `tailscale ip -4`; ostatnio Tailscale VM = 100.66.14.88).
2. Podmień `serwer.py` na nowy (z tej paczki) i uruchom:
   ```
   PBL3_KLUCZ=tajne123 python3 serwer.py
   ```
3. W przeglądarce `http://<IP_VM>:5000`. Nowa sekcja **„Ryzyko pożaru”** pokazuje dla każdego pomieszczenia wynik fuzji (zielony < 0,3, pomarańczowy = ostrzeżenie, czerwony ≥ 0,6 = ALARM).

Zasada fuzji (funkcja `ocen_pomiar` w `serwer.py`), sygnały z ostatnich 30 s w tym samym pomieszczeniu:

| Sygnał | Waga |
|---|---|
| dym PM2.5 ≥ 55 µg/m³ / ≥ 150 µg/m³ | 0,25 / 0,5 |
| czujnik płomienia KY-026 | 0,35 |
| kamera AI widzi ogień | 0,35 |
| temperatura ≥ 57 °C (jak czujka ciepła A1) / wzrost ≥ 6 °C w minutę | 0,4 / 0,3 |
| gazy TVOC ≥ 2000 ppb (CJMCU-811, tlenie) | 0,2 |

**Alarm, gdy suma ≥ 0,6**, czyli muszą się zgodzić co najmniej dwa różne zjawiska (np. dym + płomień). Pojedynczy sygnał = tylko ostrzeżenie (mniej fałszywych alarmów, np. od zapalniczki albo pary z kuchni). Przycisk alarmu działa jak dotąd: alarm od razu. „Potwierdź / wycisz” na stronie wycisza fuzję na 60 s.

---

## Część B. Pi Zero W: prawdziwe czujniki

### B1. System
Raspberry Pi Imager → **Raspberry Pi Zero W** → **Raspberry Pi OS Lite (32-bit)** (bez pulpitu, bo Zero ma 512 MB RAM). W „Edytuj ustawienia”: hostname `pizero`, użytkownik `grzegorz` + hasło, WiFi (**tylko 2,4 GHz**, Zero W nie ma 5 GHz), SSH włączone. Potem `ssh grzegorz@pizero.local`.

### B2. Podłączenie (Pi WYŁĄCZONE), schemat: `schemat_pi_zero.png`
| Element | Wyprowadzenie | Pin Pi Zero W |
|---|---|---|
| BME280 | VCC / SDA / SCL / GND | 1 (3,3V) / 3 / 5 / 9 |
| CJMCU-811 | VCC / SDA / SCL / GND **i WAK** | te same piny co BME280: 1 / 3 / 5 / 9 (równolegle, np. ten sam rząd płytki stykowej) |
| przycisk | nóżka 1 / nóżka 2 (po przekątnej) | 11 (GPIO17) / 39 (GND) |
| KY-026 | DO / + (VCC) / G (GND) | 13 (GPIO27) / 17 (**3,3V**) / 25 |
| PMS7003 | VCC / GND / RX / TX | 4 (5V) / 6 / 8 (TXD) / 10 (RXD) |
| buzzer | + / − | 12 (GPIO18) / 14 (GND) |
| PIR HC-SR501 | VCC / OUT / GND | 2 (5V) / 16 (GPIO23) / 20 |

Uwagi:
- PMS7003: **TX czujnika → pin 10 (RXD Pi), RX czujnika → pin 8 (TXD Pi)**. Czujnik zasila się z 5 V, ale jego linie danych mają 3,3 V, więc bez dzielnika. SET i RESET zostaw wolne.
- KY-026 zasilaj z **3,3 V**, wtedy wyjście DO jest bezpieczne dla GPIO. AO zostaje wolne. Próg zadziałania ustawia się potencjometrem na module.
- PIR: wyjście ma 3,3 V, można podłączyć bezpośrednio. Zworka w pozycji H (powtarzanie), potencjometr czasu na minimum. Po włączeniu potrzebuje ok. 1 min na ustabilizowanie.
- Buzzer: aktywny (sam piszczy po podaniu napięcia). Moduł 3-pinowy: VCC → 3,3 V (pin 17, razem z KY-026), I/O → pin 12, GND → pin 14. Goły buzzer bez tranzystora może brać więcej prądu, niż GPIO lubi (ok. 16 mA), więc moduł jest lepszy.
- CJMCU-811 (CCS811): **WAK musi być zwarty z GND**, inaczej układ śpi i nie odpowiada. INT, RST i ADD zostają wolne (adres 0x5A albo 0x5B, program znajdzie sam). Zasilanie 3,3 V.
- Zasilacz do Zero W min. 2 A (PMS7003 bierze ok. 100 mA z 5 V).

### B3. UART, I2C i pakiety (raz)
```
sudo raspi-config
```
- Interface Options → **Serial Port** → „login shell over serial?” **No** → „serial port hardware enabled?” **Yes**
- Interface Options → **I2C** → Enable
- Finish.

CJMCU-811 rozciąga zegar I2C, czego Raspberry Pi nie obsługuje dobrze, więc zwolnij I2C do 10 kHz (BME280 też na tym działa):
```
echo "dtparam=i2c_arm_baudrate=10000" | sudo tee -a /boot/firmware/config.txt
sudo reboot
```

```
sudo apt update
sudo apt install -y python3-gpiozero python3-serial python3-smbus2 i2c-tools
ls -l /dev/serial0          # ma istnieć
i2cdetect -y 1              # ma być 76 albo 77 (BME280) i 5a albo 5b (CJMCU-811)
```
(Na Zero W `/dev/serial0` to tzw. mini UART. Przy 9600 b/s PMS7003 działa na nim bez problemu.)

### B4. Kod
Z laptopa skopiuj paczkę i rozpakuj na Pi:
```
scp pbl3_wezly.zip grzegorz@pizero.local:~/
ssh grzegorz@pizero.local
mkdir -p ~/pbl3 && cd ~/pbl3 && unzip -o ~/pbl3_wezly.zip
cd ~/pbl3/test_serwer_czujnik/pi_wysylacz
```

### B5. Test czujników bez serwera
```
python3 test_czujnikow_zero.py
```
Na starcie buzzer piszczy 1 s. Potem co sekundę linia z odczytami, np. `{'pm1': 5, 'pm25': 8, 'pm10': 9, 'plomien': 0, 'ruch': 0, 'temp_c': 22.4, ...}`.
- Zapalniczka ok. 20-50 cm przed KY-026 → `plomien: 1`. Gdy bez ognia jest `plomien: 1`: pokręć potencjometrem, a jak to nie pomaga, zmień w `konfiguracja_pi_zero.json` `"plomien_aktywny_niski": false`.
- Ręka przed PIR → `ruch: 1`.
- CJMCU-811: `eco2_ppm` ok. 400 i `tvoc_ppb` bliskie 0 w czystym powietrzu; dym, alkohol albo marker przy czujniku → wyraźny wzrost. Nowy czujnik pierwsze 48 h się „wygrzewa”, a po każdym włączeniu potrzebuje ok. 20 min, zanim wartości są wiarygodne. `ccs_blad` albo brak odczytu: sprawdź WAK do GND i I2C 10 kHz.
- Dym (np. zgaszona zapałka) przy PMS7003 → `pm25` rośnie do setek.
- `pm_blad: brak ramek z PMS7003` → zamienione TX/RX albo UART niewłączony (B3).
- Buzzer piszczy cały czas → `"buzzer_aktywny_niski": true`.

### B6. Wysyłanie na serwer
W `konfiguracja_pi_zero.json` sprawdź `serwer` (adres Tailscale VM), `klucz` (ten sam co `PBL3_KLUCZ`) i `pomieszczenie`. Tailscale na Zero W: `curl -fsSL https://tailscale.com/install.sh | sh` i `sudo tailscale up`, tak jak na Pi Maćka. Potem:
```
python3 wysylacz.py konfiguracja_pi_zero.json
```
Na Pi: `wysłano {...} | alarm na serwerze: False`. Na stronie serwera wiersze `pi_zero_czujniki`. Płomień wysyła pomiar od razu (nie czeka 2 s).

### B7. Autostart (opcjonalnie)
```
sed -i "s|User=pi|User=$USER|; s|/home/pi/test_serwer_czujnik|$HOME/pbl3/test_serwer_czujnik|g" pbl3-zero.service
sudo cp pbl3-zero.service /etc/systemd/system/
sudo systemctl enable --now pbl3-zero
journalctl -u pbl3-zero -f
```

---

## Część C. Pi 4: ESP32-CAM + symulowane czujniki

### C1. ESP32-CAM
Wgraj na ESP32-CAM przykład **CameraWebServer** z Arduino IDE (płytka „AI Thinker ESP32-CAM”, PSRAM włączony, WiFi tej samej sieci co Pi 4). Monitor portu pokaże adres, np. `http://192.168.77.50`. ESP32-CAM można zasilać z USB Pi 4 (nakładka ESP32-CAM-MB).

### C2. Podgląd i wykrywanie ognia na Pi 4
```
sudo apt install -y python3-opencv
cd ~/pbl3/test_serwer_czujnik/kamera_ai
PBL3_SERWER=http://100.66.14.88:5000 PBL3_KLUCZ=tajne123 PBL3_POMIESZCZENIE=salon \
  python3 kamera_ai.py http://<IP_ESP32CAM>:81/stream
```
Podgląd na żywo: `http://<IP_Pi4>:8081` (z laptopa przez Tailscale też). Gdy kamera widzi ogień, wysyła na serwer sygnał `kamera_ogien` + zdjęcie (co 10 s, dopóki widzi). Kamera nie wystawia alarmu sama, tylko dokłada swoją wagę do fuzji w pomieszczeniu `salon`.

### C3. Symulowane czujniki
```
cd ~/pbl3/test_serwer_czujnik/pi_wysylacz
python3 wysylacz.py konfiguracja_pi4.json
```
Wysyła co 2 s te same pola co Pi Zero (`temp_c`, `wilgotnosc_proc`, `pm1/pm25/pm10`, `tvoc_ppb`, `eco2_ppm`, `plomien`, `ruch`, plus `"symulacja": 1`, żeby było widać, że to dane udawane). Normalnie: ok. 22 °C, 40 %, PM2.5 kilka-kilkanaście.

**Scenariusz pożaru** (w drugim terminalu na Pi 4):
```
sh pozar.sh start     # dym rośnie od razu, temperatura ok. +0,4 °C/s, płomień po ok. 15 s
sh pozar.sh stop      # koniec, wartości powoli wracają do normy
```
Przebieg sprawdzony lokalnie: po ok. 10 s ostrzeżenie (dym + wzrost temperatury, ryzyko 0,55), po ok. 15 s **ALARM** (dym + temperatura + płomień, ryzyko 0,9).

Autostart: jak w B7, tylko plik `pbl3-pi4.service`.

---

## Część D. Pokaz całości
1. VM: `serwer.py`; Pi Zero W: `pbl3-zero`; Pi 4: `pbl3-pi4` + `kamera_ai.py`.
2. Strona serwera: dwa pomieszczenia (`kuchnia` = Pi Zero W, `salon` = Pi 4), oba zielone.
3. Pi 4: `sh pozar.sh start` → po ok. 15 s ALARM dla `salon`, a buzzer na Pi Zero W zaczyna piszczeć (alarm jest dla całego budynku).
4. „Potwierdź / wycisz” na stronie → buzzer cichnie, `sh pozar.sh stop`.
5. Prawdziwy test na Pi Zero W: zapalniczka przy KY-026 = tylko ostrzeżenie (0,35); zapalniczka + dym przy PMS7003 = ALARM. Sam dym ze zgaszonej zapałki przy PMS7003 i CJMCU-811 może dać ALARM bez płomienia (gęsty dym PM2.5 ≥ 150 = 0,5 + gazy TVOC ≥ 2000 ppb = 0,2), jak przy tlącym się pożarze.

---

## Część E. Sieć: kto jest kim (Pi Zero W zamiast Pi Grzesia)

| Urządzenie | Rola | Mesh (bat0) | Co na nim działa |
|---|---|---|---|
| **Pi Alicji** (Pi 4) | bramka / agregator, kabel Ethernet do routera | 10.0.0.1, `BRAMKA=1` | tylko mesh (NAT do routera) |
| **Pi Zero W** (zamiast Pi Grzesia) | węzeł podstawowy: prawdziwe czujniki | 10.0.0.2, `BRAMKA=0` | `pbl3-zero` (czujniki) |
| **Pi Maćka** (Pi 4) | węzeł pełny: ESP32-CAM + symulowane czujniki, retransmisja w meshu | 10.0.0.3, `BRAMKA=0` | `pbl3-pi4` + `kamera_ai.py` |
| **VM serwer-bot** | serwer centralny, wystawia alarm | poza meshem (LAN + Tailscale) | `serwer.py` |
| **ESP32-CAM** | kamera | poza meshem (zwykłe WiFi routera) | CameraWebServer |

Droga danych: Pi Zero W → mesh → (Pi Maćka) → Pi Alicji → Ethernet → router → VM. Węzły wysyłają na adres Tailscale VM, więc nic się nie zmienia, gdy VM dostanie inne IP z DHCP.

Kolejność (ważne: wszystko instaluj, dopóki Zero ma jeszcze zwykłe WiFi, bo po włączeniu meshu internet idzie już przez Pi Alicji):
1. Na Pi Zero W zrób części B1-B6 na zwykłym WiFi, aż dane dochodzą na serwer.
2. Dociągnij pakiety do meshu: `sudo apt install -y batctl iw`.
3. Ustawienia meshu na Zero:
   ```
   printf 'NR=2\nBRAMKA=0\nBLOK=""\n' | sudo tee /etc/pbl3-mesh.conf
   ```
   Potem wklej całą zawartość `pbl3/etap1/mesh_autostart/instaluj.txt` (ta sama co na Pi 4) i `sudo systemctl enable pbl3-mesh`. Na Pi Maćka ustaw `NR=3`, na Pi Alicji `NR=1` i `BRAMKA=1` (jak w teście mesh).
4. Włącz najpierw Pi Alicji, potem Pi Maćka i Pi Zero W. Na Zero sprawdź:
   ```
   batctl n                 # sąsiedzi w meshu
   ping -c 3 10.0.0.1       # bramka
   tailscale status         # VM widoczna
   ```
5. Pokaz 2 skoków (jak w teście 18.5): na Zero dopisz do `BLOK` MAC Pi Alicji, a na Pi Alicji MAC Zero (`cat /sys/class/net/wlan0/address`). Wtedy dane z czujników idą przez Pi Maćka, a `batctl tr 10.0.0.1` pokaże 2 skoki.

Uwagi:
- ESP32-CAM zostaje na zwykłym WiFi routera. Pi Maćka w meshu dalej ją widzi, bo ruch do sieci domowej przechodzi przez Pi Alicji (NAT). W `kamera_ai.py` podajesz jej adres z sieci domowej, np. `http://192.168.77.50:81/stream`.
- Mesh na Pi Zero W nie był jeszcze testowany (testowaliśmy na 3× Pi 4). Zero W ma inny moduł WiFi (2,4 GHz). Jeśli `iw dev wlan0 ibss join` zwróci błąd, Zero zostaje na zwykłym WiFi + Tailscale i wszystko działa tak samo, tylko bez meshu. Wyłączenie: `sudo systemctl disable pbl3-mesh` i restart.
