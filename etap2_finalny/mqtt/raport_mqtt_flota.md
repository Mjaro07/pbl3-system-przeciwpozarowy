---
title: "PBL3 W8 – System MQTT do śledzenia floty pojazdów"
subtitle: "Grupa 4"
---

# 1. Scenariusz

Firma „TransEuro” (fikcyjna) prowadzi transport międzynarodowy na trasach Polska – Niemcy – Hiszpania – Skandynawia. Szef chce w jednym panelu widzieć pozycję każdego pojazdu i jego stan techniczny.

**Typy pojazdów**

| Typ | Przykład | Co raportuje |
|---|---|---|
| Ciągnik siodłowy | DAF XF, Volvo FH | GPS, prędkość, paliwo, AdBlue, błędy silnika (DTC), czas pracy kierowcy (tachograf) |
| Naczepa chłodnia | Schmitz Cargobull z agregatem | temperatura ładunku (2 strefy), stan agregatu, otwarcie drzwi |
| Cysterna ADR | przewóz paliw | ciśnienie, poziom, temperatura, alarm wycieku |
| Bus dostawczy | Mercedes Sprinter | GPS, paliwo, przebieg (lżejsza telematyka) |
| Naczepa bez ciągnika | stojąca na placu | tylko GPS + bateria (urządzenie na baterii, budzi się co 1 h) |

**Rodzaje łącz**

| Łącze | Gdzie | Cechy |
|---|---|---|
| LTE / 5G | większość tras w UE | szybkie, ale z przerwami (tunele, granice, roaming) |
| LTE-M / NB-IoT | naczepy na baterii | bardzo mały pobór prądu, mała przepustowość, duże opóźnienia |
| Satelita (Iridium / Starlink) | Skandynawia, promy, tereny bez zasięgu | drogie (płatne za bajt), duże opóźnienia |
| Wi-Fi bazy | na placu firmy | darmowe, szybkie – zrzut zaległych danych i logów |

W każdym pojeździe jest bramka telematyczna (klasa 2 wg RFC 7228, np. moduł z Linuksem) zbierająca dane z magistrali CAN, GPS i czujników naczepy (BLE) i łącząca się jako klient MQTT z brokerem w chmurze firmy (klaster EMQX/HiveMQ, MQTT 5 po TLS na porcie 8883). Panel szefa i system dyspozytorski są subskrybentami.

# 2. Schemat tematów

Ogólna postać: `flota/<kraj_bazy>/<typ>/<id_pojazdu>/<kategoria>[/<szczegół>]`

| Temat | Przykład treści (JSON) |
|---|---|
| `flota/pl/ciagnik/WX1234A/pozycja` | `{"lat":52.23,"lon":21.01,"v":84,"kurs":270,"t":1765700000}` |
| `flota/pl/ciagnik/WX1234A/diag/silnik` | `{"rpm":1350,"temp":88,"dtc":[]}` |
| `flota/pl/ciagnik/WX1234A/diag/paliwo` | `{"paliwo_pct":42,"adblue_pct":60}` |
| `flota/pl/ciagnik/WX1234A/kierowca` | `{"id":"K017","czas_jazdy_min":245}` |
| `flota/pl/chlodnia/NAC0099/diag/temperatura` | `{"strefa1":-18.2,"strefa2":2.9}` |
| `flota/pl/ciagnik/WX1234A/alarm` | `{"typ":"awaria_hamulcow","poziom":"krytyczny"}` |
| `flota/pl/ciagnik/WX1234A/status` | `online` / `offline` |
| `flota/pl/ciagnik/WX1234A/info` | `{"marka":"DAF","model":"XF","lacze":"LTE"}` |
| `flota/pl/ciagnik/WX1234A/polecenie/#` | polecenia z centrali do pojazdu (np. `polecenie/trasa`, `polecenie/konfig`) |

Przykładowe subskrypcje:

| Kto | Subskrypcja |
|---|---|
| Mapa szefa – wszystkie pozycje | `flota/+/+/+/pozycja` |
| Serwis – cała diagnostyka | `flota/+/+/+/diag/#` |
| Dyspozytor chłodni | `flota/+/chlodnia/+/#` |
| Centrum alarmowe | `flota/+/+/+/alarm` |
| Wszystko o jednym aucie | `flota/pl/ciagnik/WX1234A/#` |
| Lista online/offline | `flota/+/+/+/status` |

**Uzasadnienie:** hierarchia od ogółu do szczegółu pozwala jednym `+` lub `#` wybrać przekrój (typ, kraj, pojazd, kategoria). Identyfikator pojazdu (nr rejestracyjny lub VIN) jest stałym elementem tematu, więc nie trzeba go powtarzać w treści. Brak spacji i polskich znaków, małe litery. Tematy nie zaczynają się od `/` ani `$`. Polecenia mają osobną gałąź, żeby uprawnieniami (ACL) pozwolić pojazdowi tylko na odczyt `polecenie/#` i zapis reszty swojego poddrzewa.

# 3. Wykorzystanie mechanizmów MQTT

| Komunikat | QoS | Retained | Uzasadnienie |
|---|---|---|---|
| `pozycja` (co 10–30 s) | 0 | tak | Następna pozycja i tak zaraz przyjdzie, zgubienie jednej nic nie zmienia; QoS 0 nie zużywa drogiego łącza na potwierdzenia. Retained – nowo otwarta mapa od razu widzi ostatnią znaną pozycję każdego auta. |
| `pozycja` przez satelitę | 0 | tak | j.w., dodatkowo rzadziej (co 5 min) – płacimy za każdy bajt. |
| `diag/*` (co 1–5 min) | 1 | tak | Dane dla serwisu powinny dotrzeć; duplikat nie szkodzi (ten sam odczyt z tym samym znacznikiem czasu). Retained – ostatni znany stan. |
| `diag/temperatura` chłodni | 1 | tak | Potrzebna ciągłość zapisu (wymóg HACCP dla żywności); znacznik czasu w treści pozwala usunąć duplikaty. |
| `alarm` | 2 | nie | Każdy alarm musi dotrzeć dokładnie raz – duplikat wywołałby podwójną interwencję. Nie retained, bo stary alarm nie powinien „wyskakiwać” nowemu subskrybentowi jako aktualny (stan aktualny jest w `diag`). |
| `polecenie/*` z centrali | 2 | nie | Polecenie (zmiana trasy, blokada) ma być wykonane dokładnie raz. |
| `info` (marka, model, łącze) | 1 | tak | Wysyłane raz po starcie, rzadko się zmienia – retained zastępuje osobną bazę „co to za pojazd”. |
| `status` | 1 | tak | Patrz Last Will. |

**Durable connection (sesja trwała):**

- Pojazdy łączą się z `clean_session=false` (MQTT 5: `clean_start=false`, `session_expiry` = 7 dni) i stałym client ID = VIN. Subskrybują `polecenie/#` z QoS 2, więc polecenie wysłane, gdy auto jest w tunelu lub na promie, broker przechowa i dostarczy po powrocie zasięgu.
- Centrum alarmowe i archiwizator diagnostyki też mają sesję trwałą (QoS 1/2): po restarcie serwera nie gubią alarmów ani danych serwisowych wysłanych w międzyczasie.
- Mapa szefa (aplikacja webowa przez WebSocket) **nie** ma sesji trwałej – po otwarciu i tak dostaje retained pozycje, a zaległe stare pozycje są jej niepotrzebne.
- Brokerowi ustawiamy limit kolejki (np. 1000 wiadomości na klienta) i czas wygaśnięcia sesji, żeby porzucone sesje nie zapełniały pamięci.

**Buforowanie po stronie pojazdu:** gdy łącza nie ma w ogóle, bramka zapisuje dane `diag` lokalnie i wysyła je hurtem po odzyskaniu łącza (najlepiej na Wi-Fi bazy). To uzupełnia MQTT, bo QoS działa tylko na odcinku klient–broker, a nie end-to-end.

**Last Will (ostatnia wola):**

- Przy połączeniu pojazd ustawia testament: temat `.../status`, treść `offline`, QoS 1, retained. Zaraz po połączeniu sam publikuje `online` (retained).
- Gdy łącze nagle zniknie (wypadek, kradzież i odcięcie zasilania, zagłuszarka GPS/GSM), broker po upływie keep-alive (np. 60 s na LTE, 300 s na satelicie) opublikuje `offline`. Panel od razu pokazuje auto na szaro, a system może podnieść alarm, jeśli auto zniknęło w ruchu z ładunkiem.
- Przy normalnym wyłączeniu (koniec zmiany) bramka sama wysyła `offline` i rozłącza się czysto – wtedy testament nie jest wysyłany, więc nie ma fałszywego alarmu.

**Keep-alive:** dobierany do łącza – krótszy na LTE (szybkie wykrycie zaniku), dłuższy na satelicie i NB-IoT (każdy PINGREQ kosztuje energię i pieniądze).

# 4. Uzasadnienie decyzji

1. **MQTT zamiast HTTP/REST** – pojazd ma zmienne, przerywane łącze; MQTT trzyma jedno stałe połączenie z małym narzutem nagłówka (2 bajty), a centrala może wysłać polecenie do auta bez odpytywania (pub/sub zamiast polling).
2. **Hierarchia tematów `kraj/typ/id/kategoria`** – pasuje do pytań, które zadaje firma (gdzie są wszystkie auta, co z chłodniami, co z autem X), każde pytanie to jedna subskrypcja z wildcardem.
3. **Różne QoS dla różnych danych** – wyższy QoS to więcej pakietów (QoS 2 = 4 pakiety na wiadomość), czyli więcej transferu i opóźnienia. Dlatego QoS 0 dla częstych i „starzejących się” danych (pozycja), QoS 1 dla danych, które mają dotrzeć, a duplikat nie szkodzi, QoS 2 tylko dla rzadkich i krytycznych (alarmy, polecenia).
4. **Retained dla stanu, nie dla zdarzeń** – stan (pozycja, status, info) ma sens dla każdego nowego odbiorcy; zdarzenie (alarm) jest jednorazowe.
5. **Sesja trwała dla pojazdów i usług krytycznych** – łącze ginie regularnie (tunele, granice, promy), a polecenia i alarmy nie mogą przepaść.
6. **Last Will** – jedyny sposób, żeby dowiedzieć się o utracie pojazdu, gdy ten sam już nic nie może wysłać.
7. **Bezpieczeństwo** – TLS (port 8883), osobne konto i certyfikat na każdy pojazd, ACL: pojazd pisze tylko w swoim poddrzewie i czyta tylko swoje `polecenie/#`. Publiczne brokery testowe są wykluczone (dane o położeniu ładunku są wrażliwe).
