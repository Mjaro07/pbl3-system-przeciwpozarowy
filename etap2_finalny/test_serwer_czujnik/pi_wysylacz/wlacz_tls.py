"""Przełącza istniejący plik konfiguracji węzła na mTLS (reszta ustawień zostaje bez zmian).

Użycie:  python3 wlacz_tls.py <plik_konfiguracji> <nazwa_certyfikatu> <adres> [alicja|serwer]
  np.    python3 wlacz_tls.py konfiguracja_pi_zero.json pizero 100.101.102.103
         python3 wlacz_tls.py konfiguracja_pi4.json pi-macka 10.0.0.1
  Ostatni argument: do kogo węzeł wysyła; "alicja" (domyślnie, agregator na Pi Alicji, port 5443)
  albo "serwer" (wprost na VM, port 5443). Kopia starego pliku: <plik>.bez_tls
Powrót do zwykłego HTTP:  cp <plik>.bez_tls <plik>
"""
import json
import os
import shutil
import sys

if len(sys.argv) < 4:
    sys.exit(__doc__)
plik, cert, adres = sys.argv[1:4]
odbiorca = sys.argv[4] if len(sys.argv) > 4 else "alicja"
for p in (f"../tls/certy/{cert}.crt", f"../tls/certy/{cert}.key", "../tls/certy/ca.crt"):
    if not os.path.exists(p):
        sys.exit(f"Brak pliku {p}: najpierw skopiuj certyfikaty do ~/.../test_serwer_czujnik/tls/certy/")
with open(plik) as f:
    konf = json.load(f)
if not os.path.exists(plik + ".bez_tls"):
    shutil.copy(plik, plik + ".bez_tls")
konf.update({"serwer": f"https://{adres}:5443/dane", "tls_nazwa_serwera": odbiorca,
             "tls_ca": "../tls/certy/ca.crt", "tls_cert": f"../tls/certy/{cert}.crt",
             "tls_klucz": f"../tls/certy/{cert}.key"})
konf.pop("klucz", None)  # jawny klucz niepotrzebny: tożsamość potwierdza certyfikat
with open(plik, "w") as f:
    json.dump(konf, f, indent=2, ensure_ascii=False)
print(f"{plik}: wysyłka na {konf['serwer']} przez mTLS jako '{cert}' (odbiorca '{odbiorca}'). Kopia: {plik}.bez_tls")
