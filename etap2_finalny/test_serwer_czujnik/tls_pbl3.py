"""Wspólne funkcje TLS z wzajemnym uwierzytelnieniem (mTLS) dla PBL3.

Używają ich: serwer.py (VM), agregator/agregator.py (Pi Alicji), pi_wysylacz/wysylacz.py
i kamera_ai/kamera_ai.py (węzły). Tylko biblioteka standardowa Pythona.

Zasada: każde urządzenie ma certyfikat podpisany przez nasze małe CA (tls/zrob_certyfikaty.sh).
Obie strony połączenia sprawdzają certyfikat drugiej strony, więc:
  - węzeł wie, że rozmawia z prawdziwym Pi Alicji / serwerem (nie z podstawionym),
  - Pi Alicji i serwer wiedzą, który węzeł nadaje (nazwa z certyfikatu, CN),
  - treść jest szyfrowana (TLS 1.3, AES-GCM lub ChaCha20-Poly1305, klucze ECDHE).
Certyfikaty sprawdzamy po NAZWIE (np. "alicja", "serwer"), nie po IP, bo IP z DHCP/Tailscale
może się zmienić; nazwę oczekiwanego serwera podaje się w konfiguracji (tls_nazwa_serwera).
"""
import http.client
import ssl
from urllib.parse import urlsplit


def _kontekst(strona, cert, klucz, ca):
    ctx = ssl.SSLContext(strona)
    ctx.minimum_version = ssl.TLSVersion.TLSv1_3   # tylko TLS 1.3 (najnowszy, bez starych szyfrów)
    ctx.load_cert_chain(cert, klucz)               # nasz certyfikat + klucz prywatny
    ctx.load_verify_locations(ca)                  # ufamy TYLKO naszemu CA, nie publicznym
    ctx.verify_mode = ssl.CERT_REQUIRED            # druga strona MUSI pokazać certyfikat z naszego CA
    return ctx


def kontekst_serwera(cert, klucz, ca):
    """Kontekst dla strony nasłuchującej (serwer.py, agregator): wymaga certyfikatu klienta."""
    return _kontekst(ssl.PROTOCOL_TLS_SERVER, cert, klucz, ca)


def kontekst_klienta(cert, klucz, ca):
    """Kontekst dla strony wysyłającej (węzeł, agregator do serwera): pokazuje swój certyfikat
    i sprawdza certyfikat serwera (łańcuch do naszego CA + nazwa)."""
    ctx = _kontekst(ssl.PROTOCOL_TLS_CLIENT, cert, klucz, ca)
    ctx.check_hostname = True
    return ctx


def nazwa_z_certyfikatu(gniazdo):
    """CN z certyfikatu drugiej strony (np. "pizero") albo None, gdy połączenie nie jest TLS."""
    if not isinstance(gniazdo, ssl.SSLSocket):
        return None
    cert = gniazdo.getpeercert() or {}
    for rdn in cert.get("subject", ()):
        for klucz, wartosc in rdn:
            if klucz == "commonName":
                return wartosc
    return None


class _PolaczenieTLS(http.client.HTTPSConnection):
    """HTTPS, w którym nazwa sprawdzana w certyfikacie (nazwa) może być inna niż adres (IP)."""

    def __init__(self, host, port, nazwa, kontekst, timeout):
        super().__init__(host, port, context=kontekst, timeout=timeout)
        self._nazwa = nazwa

    def connect(self):
        http.client.HTTPConnection.connect(self)  # zwykłe TCP
        self.sock = self._context.wrap_socket(self.sock, server_hostname=self._nazwa)


def wyslij(url, tresc, naglowki, kontekst, nazwa_serwera=None, timeout=5):
    """POST przez HTTPS z certyfikatem klienta. Zwraca (kod, bajty odpowiedzi).
    Każdy błąd (sieć, TLS, zły certyfikat, kod HTTP >= 400) zgłasza jako OSError,
    żeby bufor w wysylacz.py traktował go jak brak połączenia."""
    u = urlsplit(url)
    sciezka = u.path or "/"
    if u.query:
        sciezka += "?" + u.query
    polaczenie = _PolaczenieTLS(u.hostname, u.port or 443, nazwa_serwera or u.hostname, kontekst, timeout)
    try:
        polaczenie.request("POST", sciezka, tresc, naglowki)
        odp = polaczenie.getresponse()
        dane = odp.read()
    except http.client.HTTPException as e:
        raise OSError(f"błąd HTTP: {e!r}") from e
    finally:
        polaczenie.close()
    if odp.status >= 400:
        raise OSError(f"serwer odpowiedział {odp.status}: {dane[:100]!r}")
    return odp.status, dane
