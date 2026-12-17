# Adresacja IPv4/IPv6 i routing

## Sieci w systemie

System składa się z trzech sieci IP:

1. **Mesh (WiFi IBSS + batman-adv, interfejs bat0)**: węzły czujnikowe i Pi Alicji. IPv4 10.0.0.0/24, IPv6 fd00:10::/64.
2. **LAN (Ethernet, router domowy)**: Pi Alicji (eth0), serwer centralny (VM). IPv4 192.168.77.0/24 z DHCP, IPv6 fd00:77::/64.
3. **VPN Tailscale (tailscale0)**: wszystkie urządzenia, dostęp zdalny i stały adres serwera. IPv4 100.64.0.0/10, IPv6 fd7a:115c:a1e0::/48.

W IPv6 użyliśmy adresów lokalnych ULA (fd00::/8). To odpowiednik prywatnych adresów IPv4, nie są routowane w internecie.

## Tabela adresów

| Urządzenie | Rola | Mesh IPv4 | Mesh IPv6 | LAN IPv4 | LAN IPv6 | Tailscale IPv4 |
|---|---|---|---|---|---|---|
| Pi Alicji (Pi 4) | bramka mesha, router | 10.0.0.1 | fd00:10::1 | 192.168.77.39 | fd00:77::39 | 100.123.241.5 |
| Pi Zero W | węzeł czujnikowy | 10.0.0.2 | fd00:10::2 | – | – | 100.89.4.62 |
| Pi Maćka (Pi 4) | węzeł (symulacja), retransmisja | 10.0.0.3 | fd00:10::3 | – | – | 100.99.255.103 |
| serwer-bot (VM) | serwer centralny | – | – | 192.168.77.43 | fd00:77::43 | 100.66.14.88 |
| router domowy | wyjście do internetu | – | – | 192.168.77.1 | – | – |

Adresy w meshu są statyczne: ostatni bajt (NR) jest ustawiany w /etc/pbl3-mesh.conf i ten sam numer służy do IPv4 (10.0.0.NR) i IPv6 (fd00:10::NR). W LAN adres IPv4 przydziela DHCP routera, dlatego węzły wysyłają dane na stały adres Tailscale serwera. Adresy Tailscale z IPv6 są w pliku adresacja_tailscale.md.

## Routing

- **W meshu** trasę wybiera batman-adv w warstwie 2. Dla IP cały mesh to jedna sieć, nawet gdy pakiet idzie przez kilka węzłów (np. Pi Zero → Pi Maćka → Pi Alicji).
- **Pi Alicji** jest routerem między meshem a LAN-em (ip_forward dla IPv4, forwarding dla IPv6).
- **IPv4:** węzły mają trasę domyślną przez 10.0.0.1. Pi Alicji robi NAT (masquerade w nftables) z 10.0.0.0/24 na eth0, więc router domowy i serwer widzą ruch z adresu 192.168.77.39.
- **IPv6:** bez NAT, trasy statyczne w obie strony. Węzły mają trasę fd00:77::/64 via fd00:10::1, a serwer fd00:10::/64 via fd00:77::39. Serwer widzi prawdziwy adres węzła (np. fd00:10::3).
- W prototypie serwer (VM) stoi w tym samym LAN-ie co agregator, dlatego trasa idzie wprost przez eth0. W docelowym układzie (rozdz. „Architektura sieci”) serwer jest poza szkołą i agregator łączy się z nim przez tunel Tailscale, a adresacja mesha i zapora na agregatorze zostają bez zmian.
- Serwer (serwer.py) nasłuchuje na `::` port 5000, więc przyjmuje pomiary po IPv4 i IPv6.
- Ustawienia są stałe: na Pi w skrypcie mesha /usr/local/bin/pbl3-mesh.sh (usługa pbl3-mesh), na VM w usłudze pbl3-ipv6.service.

## Testy (13.12.2026)

| Test | Wynik |
|---|---|
| ping -6 Pi Maćka → Pi Alicji (fd00:10::1) | 3/4 odpowiedzi, pierwszy pakiet stracony na wykrywanie sąsiada (NDP) |
| ping -6 Pi Maćka → serwer (fd00:77::43) | 4/4, 1,9–14,7 ms, TTL 63 (jeden router po drodze) |
| traceroute Pi Maćka → 192.168.77.43 | 1: 10.0.0.1, 2: 192.168.77.43 |
| traceroute -6 Pi Maćka → fd00:77::43 | 1: fd00:10::1, 2: fd00:77::43 |
| POST /dane po IPv6 (curl) | {"ok": true, "alarm": false} |
| po restarcie Pi Maćka i VM | adresy i trasy wróciły same, ping -6 3/3, TTL 63 |

Zrzuty: stan przed (ip addr, ip route, batctl n na Pi Alicji), ping IPv6 w meshu, traceroute IPv4 i IPv6, odpowiedź serwera na pomiar po IPv6, ping po restarcie.

## 6LoWPAN

6LoWPAN (IPv6 over Low-Power Wireless Personal Area Networks, RFC 4944 i RFC 6282) pozwala przesyłać IPv6 przez radio IEEE 802.15.4. Ramka 802.15.4 ma tylko 127 bajtów, a sam nagłówek IPv6 ma 40 bajtów, dlatego 6LoWPAN kompresuje nagłówki IPv6 i UDP (często do kilku bajtów) i dzieli większe pakiety na fragmenty. Routing między węzłami robi zwykle protokół RPL, a połączenie z resztą sieci IP zapewnia router brzegowy (border router). Na 6LoWPAN opiera się m.in. Thread i Matter.

W naszym prototypie 6LoWPAN nie jest użyty, bo Raspberry Pi ma tylko WiFi i Bluetooth, bez radia 802.15.4. Rolę sieci czujników pełni mesh WiFi z batman-adv. W wersji z 6LoWPAN układ wyglądałby tak samo jak teraz:

- czujniki na mikrokontrolerach z radiem 802.15.4 (np. nRF52840 lub ESP32-H2), zasilane bateryjnie,
- na Pi Alicji moduł USB 802.15.4 (np. nRF52840 Dongle) jako router brzegowy,
- sieć czujników dostałaby osobny prefiks, np. fd00:20::/64, a Pi Alicji routowałoby go do LAN-u tak, jak teraz fd00:10::/64,
- serwer nie wymagałby zmian, bo już przyjmuje pomiary po IPv6.

Zaletą byłby dużo mniejszy pobór prądu niż w WiFi, wadą mała przepustowość (250 kb/s), co i tak wystarcza na pomiary co kilka sekund.
