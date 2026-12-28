"""Testet das Skript gegen einen simulierten UniFi-Controller."""
import http.server
import json
import os
import pathlib
import ssl
import subprocess
import sys
import tempfile
import threading
import time
import unittest

SKRIPT = pathlib.Path(__file__).resolve().parent.parent / "unifi_aufraeumen.py"
TAG = 86400


def testclients():
    alt = time.time() - 200 * TAG
    weg = [{"mac": f"aa:00:00:00:00:{i:02x}", "last_seen": alt} for i in range(120)]
    bleibt = [
        {"mac": "name", "last_seen": alt, "name": "Drucker"},
        {"mac": "notiz", "last_seen": alt, "note": "Keller"},
        {"mac": "ip", "last_seen": alt, "use_fixedip": True},
        {"mac": "dns", "last_seen": alt, "local_dns_record_enabled": True},
        {"mac": "ap", "last_seen": alt, "fixed_ap_enabled": True},
        {"mac": "blockiert", "last_seen": alt, "blocked": True},
        {"mac": "neu", "last_seen": time.time() - 5 * TAG},
        {"mac": "ohne-datum"},
        {"mac": "ONLINE", "last_seen": alt},
    ]
    return weg + bleibt


class Controller(http.server.BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def antwort(self, data, code=200, header=()):
        self.send_response(code)
        for k, v in header:
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(json.dumps({"meta": {"rc": "ok"}, "data": data}).encode())

    def pfad(self):
        """Pfad ohne Präfix, oder None bei falschem Präfix."""
        p = self.server.prefix + "/api/s/default/"
        return self.path[len(p):] if self.path.startswith(p) else None

    def angemeldet(self):
        return (self.headers.get("X-API-KEY") == "schluessel"
                or "TOKEN=1" in self.headers.get("Cookie", ""))

    def do_GET(self):
        if not self.angemeldet():
            return self.antwort([], 401)
        pfad = self.pfad() or ""
        if pfad == "stat/sta":
            return self.antwort([{"mac": "online"}])
        if pfad.startswith("stat/alluser"):
            return self.antwort(self.server.clients)
        self.antwort([], 404)

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if self.path == self.server.login:
            if body["password"] != "geheim":
                return self.antwort([], 403)
            return self.antwort([], header=[("Set-Cookie", "TOKEN=1; Path=/"),
                                            ("X-CSRF-Token", "csrf")])
        csrf = self.headers.get("X-API-KEY") or self.headers.get("X-CSRF-Token") == "csrf"
        if not self.angemeldet() or not csrf:
            return self.antwort([], 403)
        if self.pfad() != "cmd/stamgr" or body["cmd"] != "forget-sta":
            return self.antwort([], 404)
        self.server.clients = [c for c in self.server.clients if c["mac"] not in body["macs"]]
        self.antwort([])


class Test(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = pathlib.Path(tmp.name)
        subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes",
                        "-keyout", "key", "-out", "cert", "-days", "2", "-subj", "/CN=test"],
                       cwd=self.dir, check=True, capture_output=True)
        self.srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Controller)
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.load_cert_chain(self.dir / "cert", self.dir / "key")
        self.srv.socket = ctx.wrap_socket(self.srv.socket, server_side=True)
        self.srv.clients = testclients()
        self.srv.prefix, self.srv.login = "/proxy/network", "/api/auth/login"
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.addCleanup(self.srv.server_close)
        self.addCleanup(self.srv.shutdown)

    def lauf(self, *args, eingabe="", pw="geheim"):
        env = dict(os.environ, UNIFI_PASS=pw, UNIFI_API_KEY="schluessel",
                   PYTHONIOENCODING="utf-8")
        return subprocess.run(
            [sys.executable, str(SKRIPT), "--host", "127.0.0.1",
             "--port", str(self.srv.server_port), "--user", "admin", *args],
            cwd=self.dir, env=env, input=eingabe, capture_output=True,
            encoding="utf-8", timeout=60)

    def pruefe_geloescht(self, r):
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual({c["mac"] for c in self.srv.clients},
                         {"name", "notiz", "ip", "dns", "ap", "blockiert",
                          "neu", "ohne-datum", "ONLINE"})
        zeilen = next(self.dir.glob("unifi_entfernt_*.csv")).read_text("utf-8").splitlines()
        self.assertEqual(len(zeilen), 121)

    def test_vorschau_loescht_nichts(self):
        r = self.lauf()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("120 zu entfernen", r.stdout)
        self.assertEqual(len(self.srv.clients), 129)

    def test_ohne_bestaetigung_loescht_nichts(self):
        self.assertIn("Abgebrochen", self.lauf("--loeschen", eingabe="nein\n").stdout)
        self.assertEqual(len(self.srv.clients), 129)

    def test_loeschen_mit_passwort(self):
        self.pruefe_geloescht(self.lauf("--loeschen", eingabe="JA\n"))

    def test_loeschen_mit_api_schluessel(self):
        self.pruefe_geloescht(self.lauf("--api-key", "--loeschen", eingabe="JA\n"))

    def test_klassischer_controller(self):
        self.srv.prefix, self.srv.login = "", "/api/login"
        self.pruefe_geloescht(self.lauf("--klassisch", "--loeschen", eingabe="JA\n"))

    def test_behalten_nennt_gruende(self):
        r = self.lauf("--behalten")
        self.assertEqual(r.returncode, 0, r.stderr)
        for g in ("name", "notiz", "ip", "dns", "ap", "blockiert", "zu-neu", "ohne-datum"):
            self.assertIn(f"[{g}]", r.stdout)
        self.assertNotIn("ONLINE", r.stdout)

    def test_auch_hebt_schutz_auf(self):
        r = self.lauf("--auch", "name,notiz,ip,dns,ap,ohne-datum", "--loeschen", eingabe="JA\n")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual({c["mac"] for c in self.srv.clients}, {"blockiert", "neu", "ONLINE"})

    def test_auch_lehnt_unbekanntes_ab(self):
        self.assertEqual(self.lauf("--auch", "blockiert").returncode, 2)

    def test_falsches_passwort(self):
        r = self.lauf(pw="falsch")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("HTTP 403", r.stderr)

    def test_zertifikat_pruefen(self):
        self.assertIn("CERTIFICATE_VERIFY_FAILED", self.lauf("--zertifikat-pruefen").stderr)


if __name__ == "__main__":
    unittest.main()
