# Szyfrowanie mTLS: Pi Maćka / Pi Zero W → Pi Alicji → serwer

## Jak to działa (do raportu)

```
Pi Maćka (cert "pi-macka") ─┐                    ┌─ HTTPS + cert "alicja" ─→ serwer.py na VM (cert "serwer", port 5443)
Pi Zero W (cert "pizero") ──┴─ HTTPS + cert ───→ Pi Alicji: agregator.py (port 5443)
```

- Mamy własne małe **CA** (urząd certyfikacji) projektu. Każde urządzenie dostaje swój certyfikat i klucz prywatny (ECDSA P-256) podpisany przez to CA.
- Każdy odcinek to osobne połączenie **TLS 1.3** (starsze wersje są odrzucane). Obie strony sprawdzają certyfikat drugiej strony. Stąd nazwa **mTLS** (mutual TLS):
  - węzeł sprawdza, że po drugiej stronie jest naprawdę `alicja` (a Pi Alicji, że naprawdę `serwer`), więc podstawiony serwer nie przejdzie,
  - Pi Alicji i serwer wpuszczają tylko urządzenia z certyfikatem z naszego CA. Bez certyfikatu albo z obcym certyfikatem połączenie jest zrywane jeszcze przed wysłaniem danych.
- Certyfikat **zastępuje jawny klucz** `X-Klucz: tajne123`, który dotąd leciał otwartym tekstem w każdym zapytaniu.
- Pi Alicji to teraz prawdziwy **agregator**. Odszyfrowuje pomiar, dopisuje nagłówek `X-Wezel-Cert` z nazwą węzła wziętą z jego certyfikatu i wysyła go dalej osobnym połączeniem TLS. Na stronie serwera w kolumnie „IP / kanał” widać np. `TLS pizero → alicja`.
- Pod spodem dalej działa Tailscale (WireGuard). To są **dwie niezależne warstwy szyfrowania**: sieciowa (WireGuard) i aplikacyjna (TLS).
- Gdy serwer nie odpowiada, Pi Alicji odsyła węzłowi błąd 502, a węzeł trzyma pomiar w swoim buforze i dosyła go później. Pomiary nie giną.

Pliki: `tls_pbl3.py` (wspólne funkcje TLS), `tls/zrob_certyfikaty.sh`, `agregator/agregator.py` + `konfiguracja_agregator.json` + `pbl3-agregator.service`, `pi_wysylacz/wlacz_tls.py`. Zmienione pliki: `serwer.py`, `pi_wysylacz/wysylacz.py`, `kamera_ai/kamera_ai.py`. Bez nowych bibliotek, wszystko jest w standardowym Pythonie.

Przetestowane u mnie na jednej maszynie (węzeł → agregator → serwer, wszystkie trzy jako osobne procesy):
| Próba | Wynik |
|---|---|
| węzeł z certyfikatem `pi-macka` → agregator → serwer | dochodzi, na serwerze `TLS pi-macka → alicja` |
| klient bez certyfikatu | odrzucony (`PEER_DID_NOT_RETURN_A_CERTIFICATE`) |
| certyfikat z innego (obcego) CA | odrzucony (`CERTIFICATE_VERIFY_FAILED`) |
| klient wymusza TLS 1.2 | odrzucony (`UNSUPPORTED_PROTOCOL`) |
| węzeł czeka na `alicja`, a odpowiada ktoś z certyfikatem `serwer` | węzeł zrywa połączenie (zła nazwa w certyfikacie) |
| zwykłe HTTP na port 5000 przy `PBL3_TYLKO_TLS=1` | 403 |
| serwer wyłączony | węzeł buforuje, po włączeniu dosyła zaległe |

Na prawdziwych Pi jeszcze tego nie uruchamialiśmy.

---

## Krok 0. Przygotowanie

Włącz VM **serwer-bot** i wszystkie trzy Pi. Wszystko robisz przez `ssh` z cmd na laptopie (w okno VirtualBox nie da się wklejać).

Potrzebne adresy Tailscale (na każdym urządzeniu: `tailscale ip -4`):
- VM: `100.66.14.88`
- Pi Zero W: `100.89.4.62` (użytkownik `grzegorz`)
- Pi Maćka: `100.99.255.103`
- Pi Alicji: **sprawdź** i wpisuj niżej zamiast `IP_ALICJI`

Użytkowników na Pi Maćka i Pi Alicji wpisuj zamiast `UZYTKOWNIK`. Folder z kodem to `~/pbl3/test_serwer_czujnik`. Jeśli na którymś Pi jest gdzie indziej, zmień ścieżkę.

## Krok 1. Nowy kod na wszystkie urządzenia

Pobierz `pbl3_tls.zip` (z projektu) na laptop. Potem w cmd, w folderze z paczką:
```
scp pbl3_tls.zip mtt@100.66.14.88:~/
scp pbl3_tls.zip grzegorz@100.89.4.62:~/
scp pbl3_tls.zip UZYTKOWNIK@100.99.255.103:~/
scp pbl3_tls.zip UZYTKOWNIK@IP_ALICJI:~/
```
Na **każdym** z nich (po `ssh`):
```
mkdir -p ~/pbl3 && cd ~/pbl3 && unzip -o ~/pbl3_tls.zip
```
Paczka nadpisuje tylko zmienione pliki i dokłada nowe. Twoje pliki `konfiguracja_*.json` zostają bez zmian.

## Krok 2. Certyfikaty (raz, na VM)

```
ssh mtt@100.66.14.88
cd ~/pbl3/test_serwer_czujnik/tls
bash zrob_certyfikaty.sh
```
Na końcu każdy certyfikat musi mieć `OK`. **`certy/ca.key` nie wychodzi z VM.** Nim podpisuje się nowe certyfikaty, np. `bash zrob_certyfikaty.sh pi-grzesia`.

Rozdaj każdemu urządzeniu tylko jego certyfikat, jego klucz i `ca.crt` (dalej na VM):
```
cd ~/pbl3/test_serwer_czujnik/tls/certy
D=pbl3/test_serwer_czujnik/tls/certy
ssh grzegorz@100.89.4.62 "mkdir -p $D" && scp ca.crt pizero.crt pizero.key grzegorz@100.89.4.62:$D/
ssh UZYTKOWNIK@100.99.255.103 "mkdir -p $D" && scp ca.crt pi-macka.crt pi-macka.key UZYTKOWNIK@100.99.255.103:$D/
ssh UZYTKOWNIK@IP_ALICJI "mkdir -p $D" && scp ca.crt alicja.crt alicja.key UZYTKOWNIK@IP_ALICJI:$D/
```
(scp poprosi o hasło każdego Pi.)

## Krok 3. Serwer na VM: włącz port mTLS 5443

```
sudo mkdir -p /etc/systemd/system/pbl3-serwer.service.d
printf '[Service]\nEnvironment=PBL3_TLS_KATALOG=tls/certy\n' | sudo tee /etc/systemd/system/pbl3-serwer.service.d/tls.conf
sudo systemctl daemon-reload && sudo systemctl restart pbl3-serwer
journalctl -u pbl3-serwer -n 5 --no-pager
```
W logu powinno być `mTLS włączone: port 5443`. Port 5000 działa dalej jak dawniej (podgląd w przeglądarce i stare węzły z kluczem), więc nic się nie psuje, zanim przestawisz węzły. Jeśli na VM działa zapora (`sudo ufw status` pokazuje `active`), wpisz `sudo ufw allow 5443/tcp`.

## Krok 4. Pi Alicji: agregator

```
ssh UZYTKOWNIK@IP_ALICJI
cd ~/pbl3/test_serwer_czujnik/agregator
python3 agregator.py
```
Powinno wypisać `nasłuch mTLS na porcie 5443, przekazuję na https://100.66.14.88:5443`. Zatrzymaj Ctrl+C i ustaw autostart (sed podmienia użytkownika i ścieżkę w pliku usługi):
```
sed -i "s#User=pi#User=$USER#; s#/home/pi/test_serwer_czujnik#$HOME/pbl3/test_serwer_czujnik#g" pbl3-agregator.service
sudo cp pbl3-agregator.service /etc/systemd/system/
sudo systemctl enable --now pbl3-agregator
journalctl -u pbl3-agregator -f
```
Zostaw to okno otwarte. Tu zobaczysz, jak przychodzą pomiary.

## Krok 5. Węzły: przełącz na mTLS

**Pi Zero W** (nowe okno cmd):
```
ssh grzegorz@100.89.4.62
cd ~/pbl3/test_serwer_czujnik/pi_wysylacz
python3 wlacz_tls.py konfiguracja_pi_zero.json pizero IP_ALICJI
sudo systemctl restart pbl3-zero
journalctl -u pbl3-zero -n 8 --no-pager
```
W logu ma być `Szyfrowanie: mTLS (TLS 1.3), odbiorca: alicja` i `wysłano ...`.

**Pi Maćka**:
```
ssh UZYTKOWNIK@100.99.255.103
cd ~/pbl3/test_serwer_czujnik/pi_wysylacz
python3 wlacz_tls.py konfiguracja_pi4.json pi-macka IP_ALICJI
sudo systemctl restart pbl3-pi4
```
Kamera AI na Pi Maćka (jeśli ją uruchamiasz):
```
cd ~/pbl3/test_serwer_czujnik/kamera_ai
PBL3_SERWER=https://IP_ALICJI:5443 PBL3_TLS_NAZWA=alicja PBL3_TLS_CA=../tls/certy/ca.crt \
PBL3_TLS_CERT=../tls/certy/pi-macka.crt PBL3_TLS_KLUCZ=../tls/certy/pi-macka.key \
python3 kamera_ai.py http://<IP_ESP32CAM>:81/stream
```
Gdy mesh jest włączony, zamiast `IP_ALICJI` możesz podać mesh-owe `10.0.0.1`. Certyfikat sprawdzany jest po nazwie, nie po IP, więc działa każdy adres Pi Alicji.

Sprawdź stronę serwera `http://100.66.14.88:5000`. W kolumnie „IP / kanał” ma być `TLS pizero → alicja` i `TLS pi-macka → alicja`.

## Krok 6. Zamknij jawne HTTP (na koniec, gdy wszystko działa)

Na VM:
```
printf '[Service]\nEnvironment=PBL3_TLS_KATALOG=tls/certy\nEnvironment=PBL3_TYLKO_TLS=1\n' | sudo tee /etc/systemd/system/pbl3-serwer.service.d/tls.conf
sudo systemctl daemon-reload && sudo systemctl restart pbl3-serwer
```
Od teraz port 5000 służy tylko do podglądu w przeglądarce. Pomiary po zwykłym HTTP przyjmuje jedynie z samej VM (127.0.0.1). Z innych adresów odpowiada 403.

**Wycofanie zmian:** na węźle `cp konfiguracja_pi_zero.json.bez_tls konfiguracja_pi_zero.json` i restart usługi. Na VM `sudo rm /etc/systemd/system/pbl3-serwer.service.d/tls.conf`, potem `daemon-reload` i `restart`.

---

## Test do raportu: Wireshark przed i po

Pakiety nagrywamy `tcpdump` na Pi Maćka (nadawca), a otwieramy w Wireshark na laptopie. Nagrywamy na interfejsie `tailscale0`, bo tam widać ruch już **po** zdjęciu szyfrowania WireGuard. To pokazuje, co widziałby ktoś, kto ominie Tailscale (albo gdyby go nie było).

**1. Przed (zwykłe HTTP).** Na Pi Maćka chwilowo przywróć starą konfigurację:
```
cd ~/pbl3/test_serwer_czujnik/pi_wysylacz
cp konfiguracja_pi4.json konfiguracja_pi4.json.tls && cp konfiguracja_pi4.json.bez_tls konfiguracja_pi4.json
sudo systemctl restart pbl3-pi4
sudo tcpdump -i tailscale0 -w ~/przed.pcap tcp port 5000      # ok. 20 s, potem Ctrl+C
```
**2. Po (mTLS):**
```
cp konfiguracja_pi4.json.tls konfiguracja_pi4.json && sudo systemctl restart pbl3-pi4
sudo tcpdump -i tailscale0 -w ~/po.pcap tcp port 5443          # ok. 20 s, potem Ctrl+C
```
(Gdy `tcpdump` nie jest zainstalowany: `sudo apt install -y tcpdump`. Gdy węzeł wysyła po meshu na 10.0.0.1, zamiast `-i tailscale0` daj `-i bat0`.)

**3. Dodatkowo, warstwa WireGuard:** `sudo tcpdump -i wlan0 -w ~/wireguard.pcap udp` (na Pi 4 z kablem: `-i eth0`). Widać tylko UDP z WireGuard i treści nie da się odczytać.

**4. Na laptop:** `scp UZYTKOWNIK@100.99.255.103:~/*.pcap .`, potem otwórz w Wireshark.

Co pokazać na zrzutach:
| Nagranie | Filtr w Wireshark | Co widać |
|---|---|---|
| `przed.pcap` | `http.request` → prawy klik → *Follow → HTTP Stream* | cały JSON z pomiarem (temp., PM2.5, pomieszczenie) i nagłówek `X-Klucz: tajne123` otwartym tekstem |
| `po.pcap` | `tls` | *Client Hello* (SNI `alicja`, TLS 1.3), *Server Hello*, potem tylko *Application Data*. Treści, klucza ani nawet certyfikatów nie widać (w TLS 1.3 certyfikaty też idą zaszyfrowane) |
| `po.pcap` | `tls.handshake.type == 1` → rozwiń *Client Hello* | wersje TLS, zestawy szyfrów (TLS_AES_256_GCM_SHA384 / CHACHA20_POLY1305), wymiana kluczy x25519 |
| `wireguard.pcap` | `udp` (prawy klik → *Decode As… → WireGuard*) | ruch tunelu WireGuard, druga, niezależna warstwa |

**Test odrzucenia (np. z VM albo laptopa z curl):**
```
curl -k https://IP_ALICJI:5443/dane -d "{}"
```
`curl` kończy się błędem (`alert certificate required`). W logu agregatora (`journalctl -u pbl3-agregator -f`) pojawia się `ODRZUCONO połączenie z ...: PEER_DID_NOT_RETURN_A_CERTIFICATE`. Ten zrzut też warto wstawić do raportu.

Pomysł na tabelę w raporcie: czas wysłania jednego pomiaru HTTP vs HTTPS (log z `time`), rozmiar zapytania w bajtach (Wireshark, *Statistics → Conversations*) i narzut handshake TLS (czas zestawienia połączenia; na Pi Zero W będzie najdłuższy, warto zmierzyć).
