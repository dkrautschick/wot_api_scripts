# WoT-Toolset: Garage aus API und Spielclient auslesen

Listet alle Panzer deiner World-of-Tanks-Garage auf, mit Ausrüstung,
Verbrauchsmaterial, Direktiven, Munition und der Besatzung samt Vorteilen.
Die Daten kommen aus zwei Quellen, die das Toolset zusammenführt:

| Angabe | Wargaming-API | Client-Mod |
| --- | :---: | :---: |
| Panzer in der Garage (Name, Nation, Stufe, Typ, Premium) | ja | ja |
| Gefechte, Siegrate, Meisterabzeichen | ja | ja |
| Durchschnittsschaden und -erfahrung | ja | ja |
| Auszeichnungsmarken | nein | ja |
| Eingebaute Module | nein | ja |
| Ausrüstung (alle Belegungen), Verbrauchsmaterial, Direktiven, Munition | nein | ja |
| Besatzung mit Vorteilen und Ausbildungsstand | nein | ja |
| Kaserne und Depotbestand | nein | ja |

Die öffentliche API gibt eingebaute Ausrüstung und Besatzung nicht heraus.
Dafür gibt es den kleinen Client-Mod in `mod/`: Er schreibt die Garage in
eine lokale JSON-Datei, sobald du im Spiel die Garage öffnest.

Jede Quelle funktioniert für sich. Mit beiden zusammen zeigt das Toolset
zusätzlich an, welche Panzer nur in einer der beiden vorkommen.

## Voraussetzungen

- Python 3.9 oder neuer. Weitere Pakete braucht das Toolset nicht.
- Für die API: eine Application ID von Wargaming (kostenlos).
- Für den Mod: World of Tanks, abgeglichen mit Version 2.4.2.1. Zum Bauen des Mod-Pakets
  wird Python 2.7 gebraucht, entweder lokal oder über GitHub Actions
  (siehe unten).

## Schnellstart

```
python -m wot_toolset
```

Das startet die Oberfläche auf `http://127.0.0.1:8765` und öffnet sie im
Browser. Die Oberfläche hat fünf Ansichten: Panzer, Besatzung, Depot, Daten
und Einstellungen.

### Ansicht „Daten“

Die Ansicht „Daten“ zeigt alles, was das Toolset kennt, als flache Tabellen.
Jede Tabelle lässt sich durchsuchen, sortieren und auf einzelne Spalten
einschränken.

| Tabelle | Inhalt | Quelle |
| --- | --- | --- |
| Panzer | eine Zeile je Panzer mit den wichtigsten Angaben | beide |
| Statistik je Gefechtsart | je Panzer und Gefechtsart alle Werte der API | API |
| Statistik aus dem Client | Zufallsgefechte je Panzer, ausführlich | Client |
| Ausrüstung, Verbrauchsmaterial und Direktiven | eine Zeile je Platz und Belegung | Client |
| Munition, Eingebaute Module | eine Zeile je Granatensorte bzw. Modul | Client |
| Besatzung | je Mitglied, auch Kaserne und Entlassene | Client |
| Vorteile der Besatzung | eine Zeile je gelerntem Vorteil | Client |
| Depot | Ausrüstung, Verbrauchsmaterial, Munition, Module, Besatzungsbücher, Reserven, Blaupausen-Fragmente | Client |
| Konto | Währungen, Premium, allgemeine Angaben | beide |
| Kontostatistik je Gefechtsart | Gesamtwerte des Kontos | API |
| Auszeichnungen des Kontos, Auszeichnungen je Panzer | Medaillen und Serien | API |
| Technische Daten | Grundausstattung laut Enzyklopädie | API |
| Persönliche Reserven, Gemietete Fahrzeuge, Persönliche Aufträge | private Kontodaten | API |

Eine Tabelle erscheint nur, wenn es Daten dafür gibt. Die Tabellen mit einer
Zeile je Panzer *und* Gefechtsart, Platz oder Vorteil sind absichtlich „lang“:
So lassen sie sich in Excel filtern und als Pivot-Tabelle auswerten.

Exportieren:

- **Diese Auswahl als CSV:** die gewählte Tabelle mit der aktuellen Suche und
  Spaltenauswahl.
- **Excel-Datei:** alle Tabellen in einer Arbeitsmappe, ein Blatt je Tabelle,
  mit fixierter Kopfzeile, Filter, echten Zahlen und echten Datumswerten.
- **ZIP:** eine CSV-Datei je Tabelle.
- **JSON:** alle Tabellen mit Spaltenbeschreibung.

### Quelle 1: Wargaming-API

1. Auf <https://developers.wargaming.net/applications/> mit dem
   Wargaming-Konto anmelden, eine Anwendung vom Typ „Standalone“ anlegen und
   die Application ID kopieren. (Typ „Server“ funktioniert nicht, der ist an
   feste IP-Adressen gebunden.)
2. In der Oberfläche unter „Einstellungen“ die Application ID eintragen und
   speichern.
3. „Bei Wargaming anmelden“ wählen. Die Anmeldung läuft auf der
   Wargaming-Seite; danach leitet Wargaming zurück zum Toolset.
4. „Aus API laden“ wählen.

Falls die Rückleitung nach der Anmeldung nicht ankommt, geht es auch von
Hand: Diese Adresse mit der eigenen Application ID im Browser öffnen und
anmelden.

```
https://api.worldoftanks.eu/wot/auth/login/?application_id=DEINE_ID&redirect_uri=https%3A%2F%2Fdevelopers.wargaming.net%2F
```

Nach der Anmeldung steht in der Adresszeile `access_token=...`. Diesen Wert
unter „Zugangsschlüssel von Hand eintragen“ einfügen. Der Schlüssel gilt nur
zusammen mit der Application ID, mit der er angefordert wurde.

### Quelle 2: Client-Mod

1. Mod-Paket bauen (eine von zwei Möglichkeiten):
   - **GitHub Actions:** Nach einem Push baut der Workflow „Mod bauen“ das
     Paket und hängt es als Artefakt `wotmod` an den Lauf. Herunterladen und
     entpacken.
   - **Lokal mit Python 2.7:** `python2.7 mod/build.py` (unter Windows
     `py -2.7 mod\build.py`). Das Paket liegt danach in `dist/`.
2. Mod installieren:
   ```
   python -m wot_toolset install-mod --game-dir "C:\Games\World_of_Tanks_EU"
   ```
   Mit `--package PFAD` gibst du ein heruntergeladenes Paket an. Der Befehl
   liest aus der `paths.xml` des Spiels, in welchen Versionsordner
   (`mods/<Version>/`) das Paket gehört, und ersetzt eine ältere Version
   dieses Mods.
3. Spiel starten und die Garage laden lassen. Der Mod schreibt
   `%APPDATA%\Wargaming.net\WorldOfTanks\wot_toolset\garage_export_<Konto>.json`
   und aktualisiert die Datei nach jeder Änderung in der Garage.
4. In der Oberfläche „Export neu einlesen“ wählen. Das Toolset findet die
   Datei selbst; ein anderer Ort lässt sich unter „Einstellungen“ eintragen.

Nach jedem Spiel-Update legt World of Tanks einen neuen Versionsordner an.
Dann `install-mod` einfach noch einmal ausführen.

### Ausprobieren ohne Spiel

`examples/beispiel_export.json` enthält eine erfundene Garage im Format des
Mods. Den Pfad unter „Einstellungen“ bei „Export-Datei des Mods“ eintragen,
dann zeigt die Oberfläche diese Daten.

## Kommandozeile

Alles geht auch ohne Browser:

```
python -m wot_toolset config --application-id DEINE_ID --realm eu --language de
python -m wot_toolset login                 # Anmeldung im Browser
python -m wot_toolset fetch                 # Garage aus der API laden
python -m wot_toolset status                # was ist eingerichtet?
python -m wot_toolset list --tier 10 --details
python -m wot_toolset export panzer    garage.csv
python -m wot_toolset export besatzung besatzung.csv
python -m wot_toolset export json      garage.json
python -m wot_toolset tabellen              # Tabellen der Ansicht „Daten“ auflisten
python -m wot_toolset export daten     daten.xlsx    # alle Tabellen; auch .zip oder .json
python -m wot_toolset export tabelle   vorteile.csv --id vorteile --suche "Sechster Sinn"
python -m wot_toolset logout
```

Die CSV-Dateien sind für Excel gemacht: UTF-8 mit Kennung, Trennzeichen `;`
(änderbar mit `--delimiter`).

## Was wo gespeichert wird

Einstellungen, Zugangsschlüssel und geladene Daten liegen außerhalb des
Repositorys in `%APPDATA%\wot_toolset` (Linux/macOS: `~/.config/wot_toolset`).
Mit der Umgebungsvariable `WOT_TOOLSET_HOME` lässt sich der Ort ändern.

- `settings.json`: Application ID, Region, Sprache, Pfade
- `token.json`: Zugangsschlüssel der Wargaming-Anmeldung, zwei Wochen gültig.
  Das Toolset verlängert ihn beim Laden, wenn er in weniger als drei Tagen
  abläuft.
- `data/`: zuletzt geladene Garage aus der API
- `cache/`: Panzernamen aus der Enzyklopädie, 14 Tage lang

## Sicherheit

- Dein Wargaming-Passwort sieht das Toolset nie. Es erhält nur den
  Zugangsschlüssel, mit dem sich Kontodaten lesen lassen.
- Die Oberfläche lauscht nur auf `127.0.0.1`. Sie nimmt Anfragen nur unter
  dieser Adresse an und Änderungen nur von der eigenen Seite. Der
  Zugangsschlüssel wird nicht an die Browser-Seite ausgegeben.
- Die Seite lädt nichts aus dem Internet nach.
- `.gitignore` schließt Zugangsschlüssel und eigene Garagendaten aus.

## Der Client-Mod

`mod/mod_garage_export.py` läuft im Spielclient (Python 2.7). Er liest nur,
was der Client in der Garage ohnehin kennt, und schreibt eine lokale Datei.
Er sendet nichts und greift nicht ins Gefecht ein. Maßgeblich für erlaubte
Mods ist die
[Fair-Play-Richtlinie von Wargaming](https://worldoftanks.eu/en/content/guide/fair_play/).

Der Mod greift über die Schnittstellen des Clients auf die Garage zu
(`IItemsCache`, `Vehicle`, `Tankman`). Geprüft sind die verwendeten Namen
gegen den Quelltext von Client **2.4.2.1 (EU)**. Solche Interna können sich
mit einem Spiel-Update ändern. Der Mod liest deshalb jedes Feld einzeln und
fängt Fehler ab: Ein umbenanntes Attribut kostet ein Feld, nicht den ganzen
Export. Was nicht lesbar war, steht im Export unter `errors` und die
Oberfläche weist darauf hin.

Fehlersuche: Der Mod schreibt beim Laden und beim ersten Export eine Zeile
mit `[wot_toolset.garage_export]` in die `python.log` im Spielordner.

### Format des Exports

```
{
  "schema": 1, "source": "client", "exportedAt": 1796300000,
  "account": {"name": "...", "databaseID": 500123},
  "client": {"realm": "EU", "version": "v.2.4.2.1 #1011"},
  "vehicles": [{
    "intCD": 5377, "name": "Tiger I", "nation": "germany", "tier": 7, "type": "heavyTank",
    "modules": {"gun": {...}, "turret": {...}, "engine": {...}, "chassis": {...}, "radio": {...}},
    "equipment":   {"installed": [{...}, {...}, null], "active": 0, "setups": [[...], [...]]},
    "equipmentSlots": [{"categories": ["firepower"], "isDynamic": false}, ...],
    "consumables": {...}, "directives": {...}, "shells": {...},
    "crew": [{"slot": 0, "roles": ["commander", "radioman"],
              "tankman": {"name": "...", "skills": [{"tag": "...", "name": "...", "level": 100}],
                          "bonusSkills": {"radioman": [{...}, null]}, "skillsEfficiency": 1.0}}],
    "stats": {"battles": 200, "wins": 110, "markOfMastery": 3, "marksOnGun": 2}
  }],
  "barracks": [ ...Besatzungsmitglieder ohne Panzer... ],
  "depot": {"equipment": [...], "consumables": [...], "directives": [...]},
  "errors": []
}
```

Ein leerer Platz bleibt als `null` in der Liste, damit die Position stimmt.
`intCD` ist dieselbe Nummer wie `tank_id` in der API; darüber werden beide
Quellen zusammengeführt.

## Stand der Prüfung

- 117 automatische Tests decken API-Client, Anmeldung, Zusammenführung,
  Tabellen, Exporte (CSV, Excel, ZIP), Web-Server, Mod-Export und Paketbau ab
  (`python -m unittest discover -s tests`).
- Die Oberfläche wurde mit Beispieldaten im Browser durchgeklickt.
- Der Workflow „Mod bauen“ kompiliert und packt den Mod mit Python 2.7 und
  lässt die Mod-Tests dort laufen.
- **Nicht** geprüft werden konnte bisher: der Mod im laufenden Spiel und
  der vollständige Ablauf gegen die echte Wargaming-API.
  Die API-Tests laufen gegen eine nachgebildete API. Die Namen der
  API-Methoden und -Felder sowie die Client-Schnittstellen sind gegen
  veröffentlichte Quellen abgeglichen, der erste echte Lauf steht aber noch
  aus.

## Aufbau

```
wot_toolset/          Toolset (Python 3, nur Standardbibliothek)
  api.py              Client für die Wargaming-API
  garage.py           Garage und Anmeldung über die API
  client_export.py    Export des Mods finden, lesen; Mod installieren
  model.py            beide Quellen zusammenführen
  datasets.py         alle Angaben als flache Tabellen (Ansicht „Daten“)
  export.py           CSV, ZIP und JSON
  xlsx.py             Excel-Arbeitsmappen schreiben
  server.py           lokale Web-Oberfläche
  web/                Seite der Oberfläche
mod/
  mod_garage_export.py   Client-Mod (Python 2.7)
  build.py               baut das .wotmod-Paket
examples/             erfundene Beispieldaten
tests/                Tests
.github/workflows/    baut das Mod-Paket mit Python 2.7
```
