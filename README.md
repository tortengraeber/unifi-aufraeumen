# unifi-aufraeumen

Entfernt verwaiste Offline-Clients gesammelt aus UniFi Network, statt jeden einzeln in der Konsole zu löschen.

Ein einzelnes Python-Skript ohne weitere Abhängigkeiten. Ohne `--loeschen` zeigt es nur an, was es entfernen würde.

> **Stand:** Gegen echten Controller getestet. Bitte zuerst die Vorschau prüfen und ein UniFi-Backup machen: Entfernte Clients lassen sich nicht wiederherstellen.

## Voraussetzungen

- Python 3.9 oder neuer
- Lokaler UniFi-Admin ohne 2FA mit Schreibrechten für Network, oder ein API-Schlüssel

## Verwendung

```bash
# Vorschau: alles, was seit mindestens 90 Tagen offline ist
python3 unifi_aufraeumen.py --host 192.168.1.1 --tage 90

# Entfernen (fragt vorher nach, Bestätigung mit JA)
python3 unifi_aufraeumen.py --host 192.168.1.1 --tage 90 --loeschen
```

| Option | Bedeutung | Standard |
|---|---|---|
| `--host` | IP oder Name der Konsole | Pflicht |
| `--port` | HTTPS-Port | `443` |
| `--site` | interner Name der Site | `default` |
| `--tage` | offline seit mindestens X Tagen | `90` |
| `--behalten` | zeigt auch, welche Offline-Clients bleiben und warum | aus |
| `--auch` | hebt einzelne Schutzgründe auf, z. B. `--auch name,ip` | leer |
| `--loeschen` | wirklich entfernen | aus |
| `--user` | lokaler Admin | wird abgefragt |
| `--api-key` | mit API-Schlüssel statt Passwort anmelden | aus |
| `--klassisch` | Controller ohne UniFi OS, meist mit `--port 8443` | aus |
| `--zertifikat-pruefen` | TLS-Zertifikat prüfen | aus |

Passwort oder Schlüssel werden abgefragt. Alternativ liest das Skript sie aus den Umgebungsvariablen `UNIFI_PASS` und `UNIFI_API_KEY`.

## Screenshots

Alle Bilder zeigen erfundene Beispieldaten.

**Vorschau**

![Vorschau: Liste der Clients, die entfernt würden](docs/demo-vorschau.png)

**Mit `--behalten`: warum Clients stehen bleiben**

![Offline-Clients mit dem Grund, warum sie bleiben](docs/demo-behalten.png)

**Entfernen mit `--loeschen`**

![Entfernen nach Bestätigung mit JA](docs/demo-loeschen.png)

## Was stehen bleibt

Verbundene und blockierte Clients werden nie gelöscht. Weitere Offline-Clients bleiben aus diesen Gründen stehen (`--behalten` zeigt sie an):

| Grund | Bedeutung | Aufheben mit |
|---|---|---|
| `zu-neu` | noch nicht so lange offline wie `--tage` | kleinerem Wert für `--tage` |
| `name` | eigener Name vergeben | `--auch name` |
| `notiz` | Notiz vorhanden | `--auch notiz` |
| `ip` | feste IP | `--auch ip` |
| `dns` | lokaler DNS-Eintrag | `--auch dns` |
| `ap` | an einen Access Point gebunden | `--auch ap` |
| `ohne-datum` | „zuletzt gesehen“ unbekannt | `--auch ohne-datum` |

Vor dem Entfernen speichert das Skript die Liste als `unifi_entfernt_<Datum>.csv` im aktuellen Ordner.

## Sicherheit

UniFi-Konsolen nutzen meist ein selbstsigniertes Zertifikat, deshalb prüft das Skript es standardmäßig nicht. Nur im eigenen Netz verwenden oder ein gültiges Zertifikat einrichten und `--zertifikat-pruefen` setzen.

Das Skript nutzt die inoffizielle API der Weboberfläche (`stat/alluser` und `cmd/stamgr` mit `forget-sta`). Ein UniFi-Update kann sie ändern.

## Tests

```bash
python3 -m unittest discover -s tests -v
```

Die Tests starten einen simulierten Controller und benötigen `openssl`.

## Lizenz

[MIT](LICENSE). Kein offizielles Produkt von Ubiquiti.
