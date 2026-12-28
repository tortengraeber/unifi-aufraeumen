#!/usr/bin/env python3
"""Entfernt verwaiste Offline-Clients gesammelt aus UniFi Network.

Nur anzeigen:  python3 unifi_aufraeumen.py --host 192.168.1.1 --tage 90
Löschen:       python3 unifi_aufraeumen.py --host 192.168.1.1 --tage 90 --loeschen

Anmeldung: API-Schlüssel (--api-key) oder lokaler Admin ohne 2FA (Standard).
Geheimnisse werden abgefragt, alternativ aus UNIFI_API_KEY / UNIFI_PASS gelesen.
Selbst gehosteter Controller ohne UniFi OS: --klassisch --port 8443

Warum bleibt ein Client stehen?  --behalten zeigt den Grund je Client.

Geschützt sind Clients mit eigenem Namen, Notiz, fester IP, lokalem DNS-Eintrag
oder AP-Bindung und Clients ohne "zuletzt gesehen". Mit --auch lässt sich der
Schutz gezielt aufheben, z. B. --auch name,ip
Verbundene und blockierte Clients werden nie gelöscht.
"""
import argparse, collections, csv, getpass, http.cookiejar, json, os, ssl, sys, time
import urllib.error, urllib.request


class Unifi:
    def __init__(self, a):
        self.base = f"https://{a.host}:{a.port}"
        self.prefix = "" if a.klassisch else "/proxy/network"
        self.site = a.site
        self.headers = {"Content-Type": "application/json"}
        ctx = ssl.create_default_context()
        if not a.zertifikat_pruefen:  # UniFi nutzt ein selbstsigniertes Zertifikat
            ctx.check_hostname = False
            ctx.verify_mode = ssl.CERT_NONE
        self.opener = urllib.request.build_opener(
            urllib.request.ProxyHandler({}),
            urllib.request.HTTPSHandler(context=ctx),
            urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
        if a.api_key:
            self.headers["X-API-KEY"] = (os.environ.get("UNIFI_API_KEY")
                                         or getpass.getpass("API-Schlüssel: "))
        else:
            user = a.user or input("Lokaler Admin: ")
            pw = os.environ.get("UNIFI_PASS") or getpass.getpass("Passwort: ")
            self.call("/api/login" if a.klassisch else "/api/auth/login",
                      {"username": user, "password": pw})

    def call(self, path, body=None):
        data = None if body is None else json.dumps(body).encode()
        req = urllib.request.Request(self.base + path, data, self.headers)
        with self.opener.open(req, timeout=180) as r:
            token = r.headers.get("X-Updated-CSRF-Token") or r.headers.get("X-CSRF-Token")
            if token:
                self.headers["X-CSRF-Token"] = token
            return json.loads(r.read() or b"{}")

    def net(self, path, body=None):
        res = self.call(f"{self.prefix}/api/s/{self.site}/{path}", body)
        if res.get("meta", {}).get("rc") != "ok":
            raise RuntimeError(f"UniFi meldet: {res.get('meta', res)}")
        return res["data"]


SCHUTZ = {"name": "name", "notiz": "note", "ip": "use_fixedip",
          "dns": "local_dns_record_enabled", "ap": "fixed_ap_enabled"}


def gruende(c, online, grenze, auch):
    """Warum der Client bleibt. Leere Liste = wird entfernt."""
    if c["mac"].lower() in online:
        return ["online"]
    g = ["blockiert"] if c.get("blocked") else []
    if not c.get("last_seen"):
        if "ohne-datum" not in auch:
            g.append("ohne-datum")
    elif c["last_seen"] >= grenze:
        g.append("zu-neu")
    return g + [k for k, feld in SCHUTZ.items() if c.get(feld) and k not in auch]


def datum(c, fmt="%Y-%m-%d"):
    return time.strftime(fmt, time.localtime(c["last_seen"])) if c.get("last_seen") else "unbekannt"


def zeile(c):
    return "  ".join([datum(c), c["mac"], c.get("name") or c.get("hostname") or "-",
                      c.get("oui") or ""])


def main():
    p = argparse.ArgumentParser(description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--host", required=True)
    p.add_argument("--port", type=int, default=443)
    p.add_argument("--site", default="default")
    p.add_argument("--user")
    p.add_argument("--api-key", action="store_true", help="API-Schlüssel statt Passwort")
    p.add_argument("--klassisch", action="store_true", help="Controller ohne UniFi OS")
    p.add_argument("--zertifikat-pruefen", action="store_true")
    p.add_argument("--tage", type=int, default=90, help="offline seit mind. X Tagen")
    p.add_argument("--loeschen", action="store_true", help="wirklich löschen")
    p.add_argument("--behalten", action="store_true",
                   help="auch zeigen, welche Offline-Clients bleiben und warum")
    p.add_argument("--auch", default="", metavar="GRUND,...",
                   help="Schutz aufheben: " + ", ".join([*SCHUTZ, "ohne-datum"]))
    a = p.parse_args()
    auch = {x.strip().lower() for x in a.auch.split(",") if x.strip()}
    if auch - {*SCHUTZ, "ohne-datum"}:
        p.error("--auch kennt nur: " + ", ".join([*SCHUTZ, "ohne-datum"]))
    if a.tage < 1:
        p.error("--tage muss mindestens 1 sein")

    u = Unifi(a)
    online = {c["mac"].lower() for c in u.net("stat/sta")}
    # within = Stunden; ohne Angabe liefert UniFi nur einen begrenzten Zeitraum
    alle = u.net("stat/alluser?type=all&conn=all&within=175200")
    grenze = time.time() - a.tage * 86400
    alle.sort(key=lambda c: c.get("last_seen") or 0)
    bewertet = [(c, gruende(c, online, grenze, auch)) for c in alle]
    weg = [c for c, g in bewertet if not g]
    bleibt = [(c, g) for c, g in bewertet if g and g != ["online"]]

    if a.behalten:
        print("Offline, bleibt stehen:")
        for c, g in bleibt:
            print(f"{zeile(c)}  [{', '.join(g)}]")
        print("\nZu entfernen:")
    for c in weg:
        print(zeile(c))
    print(f"\n{len(alle)} bekannt, {len(online)} online, "
          f"{len(bleibt)} offline behalten, {len(weg)} zu entfernen.")
    if bleibt:
        n = collections.Counter(x for _, g in bleibt for x in g)
        print("Gründe fürs Behalten: " + ", ".join(f"{k} {v}" for k, v in n.most_common()))
    if not weg:
        return
    if not a.loeschen:
        print("Nur Vorschau. Zum Entfernen --loeschen anhängen.")
        return
    if input(f"{len(weg)} Clients endgültig entfernen? Tippe JA: ").strip() != "JA":
        print("Abgebrochen.")
        return

    datei = time.strftime("unifi_entfernt_%Y%m%d_%H%M%S.csv")
    with open(datei, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["mac", "name", "hostname", "hersteller", "zuletzt_gesehen"])
        for c in weg:
            w.writerow([c["mac"], c.get("name", ""), c.get("hostname", ""),
                        c.get("oui", ""), datum(c, "%Y-%m-%d %H:%M")])
    print("Liste gespeichert:", datei)
    macs = [c["mac"] for c in weg]
    for i in range(0, len(macs), 50):
        u.net("cmd/stamgr", {"cmd": "forget-sta", "macs": macs[i:i + 50]})
        print(f"{min(i + 50, len(macs))}/{len(macs)} entfernt")


if __name__ == "__main__":
    try:
        main()
    except urllib.error.HTTPError as e:
        sys.exit(f"HTTP {e.code} bei {e.url}: {e.read().decode(errors='replace')[:300]}")
    except (urllib.error.URLError, RuntimeError, OSError) as e:
        sys.exit(f"Fehler: {e}")
    except KeyboardInterrupt:
        sys.exit("\nAbgebrochen.")
