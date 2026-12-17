# PBL3 W8 MQTT – ćwiczenia krok po kroku

Broker stawiamy na **Pi Maćka** (Pi 4, `ssh maciejjaroszuk@100.99.255.103`).
Wszystkie komendy wpisuj w sesji ssh z cmd (wklejanie z tego pliku jest OK – cudzysłowy są zwykłe ASCII, nie ze slajdów).
Do ćwiczeń z kilkoma konsolami otwórz **3–4 okna cmd** i w każdym zaloguj się przez ssh.

Broker w laboratorium: `192.168.114.10` (działa tylko w sieci labu). W domu wszystko robimy na `localhost` na Pi.

---

## Ćw. 1 – MQTT Explorer (klient okienkowy) – tylko w labie
1. Na laptopie zainstaluj MQTT Explorer (https://mqtt-explorer.com).
2. Nowe połączenie: host `192.168.114.10`, port `1883`, bez loginu.
3. Podglądaj tematy `test` i `labiot/+`.
4. Wyślij kilka wiadomości w temacie `labiot/zespol4` (nasz numer grupy).

W domu zamiast labu: host = `100.99.255.103` (Pi Maćka przez Tailscale), po zrobieniu ćw. 2.

## Ćw. 2 – Instalacja (Pi Maćka)
```bash
cd ~
git clone https://github.com/PKorpas/PractPyProg-f-IoT.git pyiot2
sudo ./pyiot2/setup.sh
sudo apt-get -y install mosquitto mosquitto-clients
mosquitto -h | head -1
```
Jeśli `setup.sh` krzyczy na `pipx install --global` (starszy system Bookworm): `sudo apt install -y pipx && pipx install uv && export PATH=$PATH:~/.local/bin`.

Strona klienta webowego + konfiguracja brokera:
```bash
sudo mkdir -p /srv/mosquitto_www
sudo cp ~/pyiot2/chapter04/mosquitto_www/* /srv/mosquitto_www/
sudo chmod -R a+rX /srv/mosquitto_www
cd ~/pyiot2/chapter04
cat pyiot.conf
sudo cp pyiot.conf /etc/mosquitto/conf.d/
sudo systemctl restart mosquitto
systemctl status mosquitto --no-pager
```
Jak coś nie działa: `sudo journalctl -u mosquitto -e`.
Jeśli na Pi działa zapora nftables (`pbl3-zapora`), trzeba wpuścić porty 1883 i 8083 (`sudo nft list ruleset` – sprawdź).

## Ćw. 3 – Klient konsolowy (pub/sub)
Konsola A:
```bash
mosquitto_sub -v -h localhost -t 'led/#'
```
Konsola B:
```bash
mosquitto_pub -h localhost -t led -m '{"level":50}'
```
W A pojawi się `led {"level":50}`. W labie to samo z `-h 192.168.114.10` i tematem `labiot/zespol4`.

## Ćw. 4 – Paho-MQTT w Pythonie (mqtt_led.py)
```bash
cd ~/pyiot2/chapter04
uv venv -p /usr/bin/python3 --seed --system-site-packages
uv pip install -r requirements.txt
source .venv/bin/activate
python mqtt_led.py --mock
```
Druga konsola:
```bash
mosquitto_pub -q 2 -h localhost -t 'led' -m '{"level":75}'
```
Przećwicz też: `--mqtt5 --debug`, `--help`, a w labie `--host 192.168.114.10`.
`--mock` = bez diody. Z prawdziwą diodą: LED + rezystor ~220 Ω na GPIO21 (pin 40) i GND (pin 39), uruchom bez `--mock`.

## Ćw. 5 – QoS
Konsola A: `mosquitto_sub -d -v -q 2 -h localhost -t "pyiot"`
Konsola B: `mosquitto_pub -d -q 1 -h localhost -t "pyiot" -m "wiadomosc"`
Zmieniaj `-q` (0/1/2) po obu stronach i patrz w `-d` na pakiety:
QoS 0 = sam PUBLISH, QoS 1 = PUBLISH + PUBACK, QoS 2 = PUBLISH, PUBREC, PUBREL, PUBCOMP.
Subskrybent dostaje **min(QoS publikacji, QoS subskrypcji)**.

## Ćw. 6 – Retained message
```bash
mosquitto_pub -r -q 2 -h localhost -t "pyiot" -m "wiadomosc ostatnia dobra"
mosquitto_sub -v -q 2 -h localhost -t "pyiot"      # od razu dostaje ją, mimo że przyszedł później
```
Ctrl+C, potem:
```bash
mosquitto_pub -q 2 -h localhost -t "pyiot" -m "wiadomosc zwykla"
mosquitto_sub -v -q 2 -h localhost -t "pyiot"
```
**Odpowiedź:** po ponownej subskrypcji dalej przychodzi „wiadomosc ostatnia dobra” – zwykła (bez `-r`) nie nadpisuje zachowanej.
Kasowanie retained: `mosquitto_pub -r -n -h localhost -t "pyiot"`.

## Ćw. 7 – Durable connection (sesja trwała)
```bash
mosquitto_sub -q 1 -h localhost -t "pyiot" -c -i mojUnikalnyId12345
# Ctrl+C
mosquitto_pub -q 2 -h localhost -t "pyiot" -m "wiadomosc 1"
mosquitto_pub -q 2 -h localhost -t "pyiot" -m "wiadomosc 2"
mosquitto_pub -q 2 -h localhost -t "pyiot" -m "wiadomosc 3"
mosquitto_sub -q 1 -h localhost -t "pyiot" -c -i mojUnikalnyId12345
```
Po powrocie przychodzą wiadomości 1, 2, 3 (+ retained z ćw. 6, jeśli nie skasowana). Bez `-c` – nic nie przyjdzie.

## Ćw. 8 – Last Will (ostatnia wola)
Konsola A (SUB+W):
```bash
mosquitto_sub -h localhost -t "pyiot" --will-topic "pyiot" --will-payload "Umarlem :-)" --will-qos 2 --will-retain -d
```
Konsola B (SUB2): `mosquitto_sub -h localhost -t "pyiot"`
Konsola C (PUB): `mosquitto_pub -h localhost -t "pyiot" -m "czesc"`
Konsola D:
```bash
ps -afux | grep mosquitto_sub
sudo kill <PID_konsoli_A>      # zwykły kill = SIGTERM -> mosquitto_sub wysyła DISCONNECT -> w MQTT 3.1.1 testamentu brak (sprawdź!)
sudo kill -9 <PID_konsoli_A>   # (uruchom A jeszcze raz) kill -9 -> zerwanie -> B dostaje "Umarlem :-)"
```
Ciekawostka: z `-V mqttv5` w konsoli A zwykły kill wysyła DISCONNECT „z testamentem” i wtedy B go dostaje.
Wariant „eleganckie zakończenie”: dodaj do A `-C 2` i wyślij 2 wiadomości z C → A sam się wyłącza, testamentu brak.
Uwaga: przez `--will-retain` testament zostaje na brokerze – skasuj go `mosquitto_pub -r -n -h localhost -t "pyiot"`.

## Ćw. 9 – Publiczne brokery (z domu też działa)
```bash
mosquitto_sub -h test.mosquitto.org -t "#" -v -C 20
mosquitto_sub -h broker.hivemq.com -t "pyiot" -v
```
Nie wysyłać tam niczego prywatnego.

## Ćw. 10 – Klient webowy (WebSocket, port 8083)
W przeglądarce na laptopie: `http://100.99.255.103:8083/` (Tailscale) albo `http://<LAN_IP_Pi>:8083/`. W labie: `http://192.168.114.10:8083/`.
Połącz, zasubskrybuj `led`, a z konsoli wyślij `mosquitto_pub -h localhost -t led -m '{"level":30}'` – pojawi się na stronie. I odwrotnie: wyślij ze strony, odbierz w `mosquitto_sub`.
Kod: `cat /srv/mosquitto_www/index.html` (body HTML / jQuery / Paho JS).

## Ćw. 11 – Raport: flota pojazdów
Gotowy szkic: `raport_mqtt_flota.md` / `.docx` w tym samym folderze.
