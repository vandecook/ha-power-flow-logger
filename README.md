# HA Power Flow Logger (Home-Assistant-Add-on)

Rein **lesender** Belastungslog für Home Assistant: schreibt jede Sekunde eine CSV-Zeile mit Netz-, Erzeuger- und Phasenleistungen, dem Alter der Werte, dem berechneten Hausverbrauch, dem Out/In-Nachbau aus den Phasen und einer Herd-Erkennung. Grundlage für eine spätere dynamische Leistungsregelung der PV-Wechselrichter.

Das Add-on schreibt **nichts** in Home Assistant, an die OpenDTU oder an Wechselrichter und legt keine Entitäten an.

Status v0.2: Kern mit pytest getestet, auf echter Hardware noch nicht gelaufen. Unterstützte Architektur: **amd64**.

Bis v0.1 war der Logger eine AppDaemon-App, siehe [AppDaemon-App (v0.1)](#appdaemon-app-v01).

## Fragen, die der Log beantworten soll
- Wie hoch sind Hausverbrauch und Netzbezug im Sekundenraster, und wann treten Spitzen auf (Herd, Wärmepumpe, Klimaanlage)?
- Wie schnell liefern die einzelnen Quellen ihre Werte (Alter der Werte in Sekunden)?
- Wie weit weichen die Netz-Messung am Hausanschluss und der Zähler des Netzbetreibers (AMIS) voneinander ab, gesamt und getrennt nach Bezug und Einspeisung?
- Wann läuft der Herd (Erkennung aus dem Lastsprung)?

## Installation
Voraussetzung: Home Assistant OS oder Supervised (Add-ons/Apps), Sensoren mit Leistung in **W**.

1. **Backup** von Home Assistant anlegen.
2. **Repository hinzufügen:** Einstellungen, Apps (früher Add-ons), Store, Menü oben rechts, Repositories, `https://github.com/vandecook/ha-power-flow-logger` eintragen.
3. **Power Flow Logger** im Store auswählen und installieren. Das Image wird auf dem Gerät gebaut (reines Python, keine nativen Pakete).
4. **Konfiguration:** Reiter Konfiguration. Die Optionen erscheinen als YAML. Alle `sensor.my_…` durch die eigenen Entitäten ersetzen (siehe [Konfiguration](#konfiguration)), speichern.
5. **Starten** und Start beim Booten sowie Watchdog aktivieren.
6. **Protokoll prüfen:** `Mit Home Assistant verbunden (…)` und `Belastungslog gestartet (…)`. Konfigurationsfehler stehen dort mit Grund, das Add-on startet dann nicht.
7. **Vorzeichen prüfen:** nachts ohne PV einen Verbraucher einschalten. `netz_<name>_w` und die Phasenwerte müssen steigen, sonst `invert: true`.

## Update
Home Assistant zeigt neue Versionen im Store bzw. unter Einstellungen, Updates an. Änderungen stehen im [CHANGELOG](power_flow_logger/CHANGELOG.md). Konfiguration und Logdaten bleiben erhalten. Neue Optionen haben Standardwerte.

Ändern sich durch ein Update oder eine neue Konfiguration die Spalten, beginnt am selben Tag eine neue Datei mit Suffix (`lastlog_JJJJ-MM-TT_2.csv`).

## Konfiguration
Die Optionen werden im Add-on-UI als YAML bearbeitet und beim Start geprüft. Struktur wie bei v0.1 (`grids`, `primary_grid`, `inverters`, `others`), neu sind `phases`, `reference`, `herd_detect` und `log_level`.

```yaml
interval: 1                     # Sekunden zwischen den Zeilen
log_dir: /config/lastlog        # siehe "Log-Ordner"
compress: true                  # abgeschlossene Tage als .csv.gz packen
retention_days: 30              # Dateien älter als N Tage löschen (0 = nie)
# duration_days: 14             # nach N Tagen selbst stoppen (leer/0 = unbegrenzt)
log_level: info                 # debug, info, warning, error

grids:                          # Netzquellen, Bezug +, Einspeisung -
  hausanschluss:
    entity: sensor.shelly_total_power_mqtt   # EIN Sensor mit Vorzeichen (optional invert: true)
  amis:
    in: sensor.amis_main_active_power_in     # ODER zwei vorzeichenlose Sensoren (je >= 0)
    out: sensor.amis_main_active_power_out
primary_grid: hausanschluss     # Basis für den Verbrauch; Differenz = primär minus andere

inverters:                      # Erzeuger (AC in W, Abgabe +), zählen in den Verbrauch
  hoymiles_1600:
    entity: sensor.hoymiles_1600_4t_power
    optional: true              # fehlt/unavailable -> 0 W
  # neo_800:
  #   entity: sensor.TODO
  #   enabled: input_boolean.TODO   # "off" -> 0 W, macht die Quelle optional

others:                         # nur Log, nicht im Verbrauch
  wp: sensor.e10_lwz303_active_power_in

phases:                         # Phasenleistungen (Bezug +, Einspeisung -)
  shelly:                       # Name -> Spalten shelly_l1_w ... shelly_out_w
    l1: sensor.shelly_phase_a_mqtt
    l2: sensor.shelly_phase_b_mqtt
    l3: sensor.shelly_phase_c_mqtt
    # invert: true              # falls Bezug negativ geliefert wird

reference: amis                 # Netzquelle mit in/out für den Out/In-Vergleich

herd_detect:
  enabled: true
  step_w: 1500                  # EIN: Sprung >= step_w ...
  window_s: 6                   # ... innerhalb von window_s Sekunden
  release_w: 600                # AUS: Last < Vorwert + release_w ...
  hold_tail_s: 30               # ... plus Nachlauf
  hold_max_s: 600               # höchstens so lange nach dem Einschalten
```

**Regeln:**
- Namen (`hausanschluss`, `hoymiles_1600`, …) werden zu Spaltennamen: nur Buchstaben, Ziffern und `_`, jeder Name nur einmal.
- Je Netzquelle genau eine Variante: `entity` **oder** `in` und `out`.
- `reference` muss eine Netzquelle mit `in` und `out` sein. Ohne `reference` entfallen die beiden `diff_out_…`/`diff_in_…`-Spalten, ohne `phases` alle Phasenspalten.
- **MQTT oder Integration:** Welche Sensoren verwendet werden, entscheidet allein die Konfiguration. Die Shelly-Werte über MQTT (z. B. `sensor.shelly_total_power_mqtt`, `sensor.shelly_phase_a_mqtt` …) kommen etwa 0,2 s früher als über die Shelly-Integration und sind deshalb als primäre Quelle empfohlen. Die Integration kann als weitere Netzquelle zum Vergleich mitlaufen. Wechseln heißt nur die Entitäten tauschen.
- **SOC, WR-Limit, Klima** einfach unter `others` eintragen, sobald die Entitäten feststehen (z. B. `turm1_soc: sensor.…`). Mit `optional: true` bleibt der Log auch ohne den Wert vollständig.

### Log-Ordner
- `/config/lastlog` (Standard) ist der eigene Konfigurationsordner des Add-ons. Auf dem Host bzw. per SSH, Samba oder Datei-Editor: `/app_configs/<id>_power_flow_logger/lastlog/` (ältere Installationen: `/addon_configs/…`).
- `/share/lastlog` ist ebenfalls möglich (Samba-Freigabe `share`).
- Der Ordner wird bei Bedarf angelegt.

### Speicherplatz und Laufzeit
- **Packen:** beim Start und täglich ab 00:05 Uhr werden alle Tagesdateien vor heute als `.csv.gz` gepackt.
- **Aufbewahrung:** Dateien `lastlog_JJJJ-MM-TT[_N].csv[.gz]` älter als `retention_days` werden gelöscht, andere Dateien bleiben unberührt.
- **Aufzeichnungsdauer:** mit `duration_days` stoppt der Log nach dieser Zeit (Startzeitpunkt in `.lastlog_start` im `log_dir`, übersteht Neustarts). Zum Neustart die Datei löschen oder den Wert erhöhen.
- Grob 10 bis 25 MB pro Tag ungepackt (Schätzung aus der Zeilenlänge, nicht gemessen).

## Vorzeichen und Formeln
- **Netz:** Bezug positiv, Einspeisung negativ. Zwei vorzeichenlose Sensoren: `Netz = in − out`.
- **Verbrauch:** `Netz (primär) + Σ Erzeuger`. Nur gültig, wenn alle Werte vorliegen oder fehlende optionale Quellen als 0 W zählen.
- **Fehlt ein benötigter Wert, bleibt die Zelle leer.** Nichts wird geschätzt. Auch bei unterbrochener Verbindung zu HA bleiben die Zellen leer.
- **Out/In-Nachbau aus den Phasen:** `<g>_out_w` = Betrag der Summe der negativen Phasen, `<g>_in_w` = Summe der positiven Phasen. Hintergrund: Beim AMIS sind `in` und `out` gleichzeitig > 0, der Netzbetreiber zählt Einspeisung je Phase (saldiert nicht über die Phasen). `in − out` ergibt wieder die Summe der Phasen.
- **Differenzen:** `diff_<primär>_minus_<name>_w = Netz(primär) − Netz(name)`, `diff_out_<g>_minus_<ref>_w = <g>_out_w − <ref>_out`, `diff_in_<g>_minus_<ref>_w = <g>_in_w − <ref>_in`.

## Herd-Erkennung (nur Spalten)
Eingang ist die Gesamtlast `verbrauch_w` (Netz + WR-Erzeugung). Die Messkette hat etwa 2 s Latenz.
- **EIN**, wenn die Last innerhalb von `window_s` um mindestens `step_w` über das Minimum im Fenster (Vorwert) steigt.
- Der Zustand bleibt, bis die Last unter **Vorwert + `release_w`** fällt, danach `hold_tail_s` Nachlauf. Steigt die Last im Nachlauf wieder, beginnt er neu.
- Spätestens `hold_max_s` nach dem Einschalten ist der Zustand wieder AUS, ein neuer Sprung setzt ihn erneut.
- Fehlt die Last, bleibt der Zustand unverändert.

Auswertung an den Logs vom 19.11. bis 04.12. (vor dem Umbau): etwa 95 % der Einschaltvorgänge ab 1800 W erkannt, etwa 2 s Verzug. Eine Referenzmessung am Herd gibt es nicht, die Plausibilität wird an den Kochzeiten geprüft. Nachspielen an eigenen Logs:

```
python tools/herd_replay.py lastlog_2026-11-19.csv.gz lastlog_2026-11-20.csv.gz
```

Die Erkennung schaltet nichts, sie liefert nur die Spalten.

## CSV-Ausgabe
Eine Datei pro Tag, `lastlog_JJJJ-MM-TT.csv`. Leere Zelle = Wert nicht verfügbar. Spalten in dieser Reihenfolge (1 bis 6 unverändert wie v0.1):

1. `ts`: Zeitstempel (lokal, ISO, Sekunden).
2. Rohwerte aller Quellen (`grids`, `inverters`, `others`), bei Paaren `<name>_in` und `<name>_out`.
3. `<name>_age_s`: Alter in Sekunden seit `last_updated`.
4. `netz_<name>_w`: Netzleistung je Quelle.
5. `verbrauch_w`: Hausverbrauch.
6. `diff_<primär>_minus_<name>_w`: Differenz zu jeder weiteren Netzquelle.
7. Je Phasengruppe `<g>`: `<g>_l1_w`, `<g>_l2_w`, `<g>_l3_w`, `<g>_l1_age_s`, `<g>_l2_age_s`, `<g>_l3_age_s`, `<g>_out_w`, `<g>_in_w`, mit `reference` zusätzlich `diff_out_<g>_minus_<ref>_w`, `diff_in_<g>_minus_<ref>_w`.
8. `herd_detect` (0/1), `herd_step_w` (Sprunghöhe, nur wenn aktiv), `herd_since_s` (Sekunden seit EIN, nur wenn aktiv).

Ändern sich die Spalten am selben Tag, beginnt eine neue Datei mit Suffix `_2`, `_3`, …

Die Altersspalten beruhen auf `last_updated`. Bei konstanten Werten (z. B. 0 W) steigt das Alter weiter, weil HA den Zeitstempel dann nicht ändert.

## Umstellung von AppDaemon ohne Datenlücke
1. Add-on installieren und mit **anderem** Log-Ordner (z. B. `log_dir: /config/lastlog_test`) **parallel** zur AppDaemon-App laufen lassen.
2. Nach einigen Stunden die Dateien Spalte für Spalte nach Namen vergleichen (gleiche Quellen müssen bis auf Rundung und etwa 1 s Zeitversatz übereinstimmen).
3. Bei Übereinstimmung die AppDaemon-App deaktivieren (Block `power_flow_logger:` in `apps.yaml` auskommentieren) und im Add-on `log_dir` auf `/config/lastlog` stellen.

Die alten Dateien bleiben im AppDaemon-Ordner liegen. Zum Testen eines Branches das Repository als `https://github.com/vandecook/ha-power-flow-logger#<branch>` eintragen.

## Entwicklung
```
power_flow_logger/            Add-on
  config.yaml Dockerfile run.sh requirements.txt
  app/core/                   reiner Kern, kein HA-Zugriff (compute, detect, config, csvlog)
  app/adapters/ha_ws.py       WebSocket-Abo über den Supervisor-Proxy (nur lesend)
  app/main.py                 Schleife, Verdrahtung
tests/                        pytest
tools/herd_replay.py          Herd-Erkennung an Logdateien nachspielen
```

```
pip install pytest websocket-client
python -m pytest
```

Tests gegen echte Logdateien: Dateien und eine `options.json` nach `tests/data/` legen (in `.gitignore`), siehe `tests/test_real_logs.py`.

## AppDaemon-App (v0.1)
Die frühere AppDaemon-App liegt noch unter `apps/power_flow_logger/` und im Tag `v0.1` (Anleitung im README des Tags). Sie wird nach der Umstellung nicht weiterentwickelt.

## Sicherheit und Datenschutz
- Rein lesend: das Add-on meldet sich am WebSocket an und abonniert Zustände (`subscribe_entities`), sonst nichts. Der Supervisor-Proxy hätte Admin-Rechte, genutzt werden sie nicht.
- Das Token kommt vom Supervisor aus der Umgebung (`SUPERVISOR_TOKEN`), nichts steht im Code.
- Keine Logdaten (CSV) und keine Zugangsdaten ins Repo (siehe `.gitignore`).
