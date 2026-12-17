# NAT, VLAN i zapora sieciowa

Wszystkie trzy mechanizmy działają na Pi Alicji, które jest bramką między meshem (bat0) a siecią LAN (eth0). Konfiguracja jest w nftables i wczytuje się automatycznie przy starcie przez skrypt mesha (/usr/local/bin/pbl3-mesh.sh, usługa pbl3-mesh).

## NAT

Węzły w meshu mają prywatne adresy 10.0.0.0/24, których router domowy nie zna. Pi Alicji zamienia adres źródłowy pakietów wychodzących przez eth0 na swój (masquerade):

```
table ip pbl3nat {
  chain post {
    type nat hook postrouting priority 100;
    ip saddr 10.0.0.0/24 oifname "eth0" masquerade
  }
}
```

Dla IPv6 NAT nie jest używany: sieć fd00:10::/64 jest routowana do LAN-u wprost (trasy statyczne, patrz adresacja_routing.md).

Test (tcpdump na serwerze, ping z Pi Maćka 10.0.0.3 / fd00:10::3):

| Protokół | Adres źródłowy widziany przez serwer |
|---|---|
| IPv4 | 192.168.77.39 (adres Pi Alicji, po NAT) |
| IPv6 | fd00:10::3 (prawdziwy adres węzła, bez NAT) |

## Zapora (nftables, tabela inet pbl3fw)

Zapora filtruje ruch przechodzący przez bramkę (łańcuch forward). Zasada najmniejszych uprawnień: węzeł czujnikowy potrzebuje tylko wysłać pomiar na serwer, więc tylko to i niezbędne usługi są dozwolone, a resztę blokujemy i logujemy.

Z mesha do LAN-u i internetu dozwolone są:
- serwer 192.168.77.43 i fd00:77::43, TCP 5000 (pomiary),
- ICMP i ICMPv6 (ping, wykrywanie sąsiadów),
- DNS (53), NTP (123), HTTP/HTTPS (80, 443) do aktualizacji,
- Tailscale (UDP 41641, STUN 3478).

Z LAN-u do mesha wpuszczamy tylko ICMP, Tailscale i odpowiedzi na połączenia nawiązane przez węzły (ct state established,related). Ma to znaczenie dla IPv6, gdzie nie ma NAT i węzły byłyby osiągalne z LAN-u bezpośrednio.

Test z Pi Maćka:

| Próba | Wynik |
|---|---|
| curl http://192.168.77.43:5000/api | 200, przepuszczone |
| curl http://[fd00:77::43]:5000/api | 200, przepuszczone |
| ssh mtt@192.168.77.43 (TCP 22) | timeout, zablokowane |

W logu jądra Pi Alicji: `PBL3-ZAPORA IN=bat0 OUT=eth0 SRC=10.0.0.3 DST=192.168.77.43 PROTO=TCP DPT=22`, licznik reguły drop: 3 pakiety.

## VLAN

W meshu wydzieliliśmy VLAN 10 (IEEE 802.1Q, interfejs bat0.10, sieć 10.0.10.0/24) przeznaczony tylko do danych z czujników. Batman-adv przenosi ramki z tagiem VLAN przez cały mesh, także przez węzły pośrednie. Nieoznaczony bat0 zostaje siecią zarządzania (ssh, aktualizacje, Tailscale).

| Sieć | Interfejs | Adresy | Dostęp |
|---|---|---|---|
| zarządzanie | bat0 | 10.0.0.0/24, fd00:10::/64 | serwer, internet (80/443, DNS, NTP), Tailscale |
| VLAN 10 czujniki | bat0.10 | 10.0.10.0/24 | tylko serwer TCP 5000 i ping |

Reguły dla VLAN-u są w osobnej tabeli inet pbl3vlan. Na węźle ruch z adresu 10.0.10.x idzie przez bramę VLAN-u 10.0.10.1 (osobna tablica routingu: ip rule from 10.0.10.3 table 10).

Test z Pi Maćka:

| Próba | Wynik |
|---|---|
| curl --interface 10.0.10.3 http://192.168.77.43:5000/api | 200 |
| curl --interface 10.0.10.3 http://example.com | zablokowane (timeout), log PBL3-VLAN10 IN=bat0.10 DPT=80 |
| curl http://example.com (z bat0) | 200 |

Dzięki temu nawet przejęty węzeł czujnikowy w VLAN-ie 10 nie może łączyć się z internetem ani z innymi urządzeniami w LAN-ie, tylko z serwerem.

## Pliki

- etap2/siec/pbl3-zapora.nft: zapora (tabela inet pbl3fw), na Pi Alicji w /etc/pbl3-zapora.nft
- etap2/siec/pbl3-zapora-vlan.nft: reguły i NAT dla VLAN-u 10, na Pi Alicji w /etc/pbl3-zapora-vlan.nft
- etap1/mesh_autostart/pbl3-mesh.sh: mesh, IPv6, VLAN, wczytanie zapory przy starcie
- etap2/siec/pbl3-ipv6.service: IPv6 i trasa do mesha na serwerze

Zrzuty do wstawienia: nft list table ip pbl3nat, tcpdump na serwerze (IPv4 po NAT i IPv6 bez NAT), test zapory (curl 200 i ssh timeout), log PBL3-ZAPORA, test VLAN-u (serwer 200, internet z VLAN-u zablokowany), log PBL3-VLAN10.
