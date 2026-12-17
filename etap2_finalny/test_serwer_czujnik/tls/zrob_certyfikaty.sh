#!/usr/bin/env bash
# Tworzy małe CA projektu PBL3 i certyfikaty dla każdego urządzenia (mTLS).
# Uruchom RAZ na serwerze (VM serwer-bot):  bash zrob_certyfikaty.sh
# Wynik w folderze certy/ obok skryptu:
#   ca.crt            certyfikat CA        -> kopiujesz na KAŻDE urządzenie
#   ca.key            klucz CA             -> NIGDZIE nie kopiujesz (tylko nim podpisujesz nowe certyfikaty)
#   serwer.crt/.key   serwer.py na VM      (strona serwera)
#   alicja.crt/.key   agregator na Pi Alicji (serwer dla węzłów + klient dla serwera)
#   pi-macka.crt/.key Pi Maćka (wysylacz.py i kamera_ai.py)
#   pizero.crt/.key   Pi Zero W (wysylacz.py)
# Dodatkowy węzeł później:  bash zrob_certyfikaty.sh nowy-wezel   (CA zostaje to samo)
# Klucze: ECDSA P-256 (szybkie także na Pi Zero W). Ważność: CA 10 lat, urządzenia ~2 lata.
set -euo pipefail
cd "$(dirname "$0")"
mkdir -p certy
cd certy
umask 077   # klucze prywatne tylko dla właściciela

if [ ! -f ca.key ]; then
  openssl ecparam -name prime256v1 -genkey -noout -out ca.key
  openssl req -x509 -new -key ca.key -sha256 -days 3650 -subj "/O=PBL3 Grupa 4/CN=PBL3 CA" \
    -addext "basicConstraints=critical,CA:TRUE,pathlen:0" \
    -addext "keyUsage=critical,keyCertSign,cRLSign" -out ca.crt
  echo "utworzono CA: certy/ca.crt"
fi

zrob() {   # zrob <nazwa> <extendedKeyUsage>
  local n=$1 eku=$2
  if [ -f "$n.crt" ]; then echo "$n.crt już jest, pomijam (usuń go, żeby zrobić nowy)"; return; fi
  openssl ecparam -name prime256v1 -genkey -noout -out "$n.key"
  openssl req -new -key "$n.key" -subj "/O=PBL3 Grupa 4/CN=$n" -out "$n.csr"
  printf 'basicConstraints=critical,CA:FALSE\nkeyUsage=critical,digitalSignature\nextendedKeyUsage=%s\nsubjectAltName=DNS:%s\n' \
    "$eku" "$n" > "$n.ext"
  openssl x509 -req -in "$n.csr" -CA ca.crt -CAkey ca.key -CAcreateserial -days 825 -sha256 \
    -extfile "$n.ext" -out "$n.crt" 2>/dev/null
  rm -f "$n.csr" "$n.ext"
  echo "utworzono certy/$n.crt + $n.key ($eku)"
}

if [ $# -gt 0 ]; then
  for n in "$@"; do zrob "$n" clientAuth; done
else
  zrob serwer   serverAuth
  zrob alicja   serverAuth,clientAuth
  zrob pi-macka clientAuth
  zrob pizero   clientAuth
fi
chmod 644 ./*.crt
echo
echo "Sprawdzenie:"; for c in *.crt; do [ "$c" = ca.crt ] || openssl verify -CAfile ca.crt "$c"; done
